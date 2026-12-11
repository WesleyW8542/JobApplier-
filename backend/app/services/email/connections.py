"""Session-bound OAuth handshakes and encrypted mailbox connections."""

import hashlib
import secrets
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.crypto import DecryptionError
from app.models.base import utcnow
from app.models.email import EmailConnection, EmailOAuthState
from app.models.user import User
from app.services.credentials.vault import CredentialVault, VaultUnavailable
from app.services.email import oauth
from app.services.email.schemas import ConnectionOut, ProviderOut

PROVIDERS: tuple[oauth.Provider, ...] = ("gmail", "outlook")


class ConnectionNotFound(Exception):
    pass


def _owner_lock(db: Session, user_id: uuid.UUID) -> None:
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def _connection(
    db: Session, user_id: uuid.UUID, provider: oauth.Provider
) -> EmailConnection | None:
    return db.scalar(
        select(EmailConnection).where(
            EmailConnection.user_id == user_id,
            EmailConnection.provider == provider,
        )
    )


def _digest(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def list_connections(db: Session, vault: CredentialVault, user_id: uuid.UUID) -> list[ProviderOut]:
    rows = db.scalars(select(EmailConnection).where(EmailConnection.user_id == user_id))
    connected = {row.provider: ConnectionOut.model_validate(row) for row in rows}
    results = []
    for provider in PROVIDERS:
        callback = None
        try:
            config = oauth.configuration(vault.settings, provider)
            callback = config.redirect_uri
            configured = True
        except oauth.OAuthError:
            configured = False
            try:
                callback = oauth.redirect_uri(vault.settings, provider)
            except oauth.OAuthError:
                pass
        results.append(
            ProviderOut(
                provider=provider,
                configured=configured,
                redirect_uri=callback,
                connection=connected.get(provider),
            )
        )
    return results


def start(
    db: Session,
    vault: CredentialVault,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    provider: oauth.Provider,
) -> str:
    config = oauth.configuration(vault.settings, provider)
    _owner_lock(db, user_id)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    state_hash = _digest(state)
    box = vault.for_user(db, user_id, create=True)
    db.execute(
        delete(EmailOAuthState).where(
            EmailOAuthState.user_id == user_id,
            (EmailOAuthState.expires_at <= utcnow())
            | ((EmailOAuthState.provider == provider) & (EmailOAuthState.session_id == session_id)),
        )
    )
    db.add(
        EmailOAuthState(
            state_hash=state_hash,
            user_id=user_id,
            provider=provider,
            session_id=session_id,
            verifier_ciphertext=box.encrypt(
                verifier, user_id=user_id, purpose=f"oauth:{state_hash}"
            ),
            expires_at=utcnow() + timedelta(minutes=10),
        )
    )
    db.commit()
    return oauth.authorization_url(config, provider, state, verifier)


def _store_tokens(
    db: Session,
    vault: CredentialVault,
    row: EmailConnection,
    tokens: oauth.Tokens,
) -> None:
    row.token_ciphertext = vault.for_user(db, row.user_id).encrypt(
        tokens.model_dump_json(),
        user_id=row.user_id,
        purpose=f"email:{row.id}",
    )
    row.expires_at = utcnow() + timedelta(seconds=tokens.expires_in)
    row.status = "connected"


def _open_tokens(db: Session, vault: CredentialVault, row: EmailConnection) -> oauth.Tokens:
    try:
        payload = vault.for_user(db, row.user_id).decrypt(
            row.token_ciphertext,
            user_id=row.user_id,
            purpose=f"email:{row.id}",
        )
        return oauth.Tokens.model_validate_json(payload)
    except (DecryptionError, ValueError) as exc:
        raise VaultUnavailable("The mailbox token could not be opened.") from exc


def complete(
    db: Session,
    vault: CredentialVault,
    client: httpx.Client,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    provider: oauth.Provider,
    state: str,
    code: str | None,
) -> str:
    _owner_lock(db, user_id)
    state_hash = _digest(state)
    encrypted_verifier = db.scalar(
        delete(EmailOAuthState)
        .where(
            EmailOAuthState.user_id == user_id,
            EmailOAuthState.session_id == session_id,
            EmailOAuthState.provider == provider,
            EmailOAuthState.state_hash == state_hash,
            EmailOAuthState.expires_at > utcnow(),
        )
        .returning(EmailOAuthState.verifier_ciphertext)
    )
    if encrypted_verifier is None:
        return "invalid_state"
    if code is None:
        db.commit()
        return "cancelled"

    try:
        config = oauth.configuration(vault.settings, provider)
        verifier = vault.for_user(db, user_id).decrypt(
            encrypted_verifier,
            user_id=user_id,
            purpose=f"oauth:{state_hash}",
        )
        tokens = oauth.exchange(client, config, code, verifier)
        subject, mailbox = oauth.identity(client, config, provider, tokens.access_token)
        row = _connection(db, user_id, provider)
        if row is not None and row.subject_id.casefold() != subject.casefold():
            db.commit()
            return "different_mailbox"
        if row is None:
            row = EmailConnection(
                id=uuid.uuid4(),
                user_id=user_id,
                provider=provider,
                mailbox=mailbox,
                subject_id=subject,
            )
        _store_tokens(db, vault, row, tokens)
        row.mailbox = mailbox
        db.add(row)
    except (oauth.OAuthError, VaultUnavailable, DecryptionError):
        db.commit()
        return "connection_failed"
    db.commit()
    return "connected"


def check(
    db: Session,
    vault: CredentialVault,
    client: httpx.Client,
    user_id: uuid.UUID,
    provider: oauth.Provider,
) -> EmailConnection:
    config = oauth.configuration(vault.settings, provider)
    _owner_lock(db, user_id)
    row = _connection(db, user_id, provider)
    if row is None:
        raise ConnectionNotFound
    tokens = _open_tokens(db, vault, row)
    try:
        if row.expires_at <= utcnow() + timedelta(seconds=30) or row.status == "reconnect":
            if not tokens.refresh_token:
                raise oauth.ReconnectRequired("This connection has no refresh token.")
            tokens = oauth.refresh(client, config, tokens.refresh_token)
            _store_tokens(db, vault, row, tokens)
        subject, mailbox = oauth.identity(client, config, provider, tokens.access_token)
        if subject.casefold() != row.subject_id.casefold():
            raise oauth.ReconnectRequired("This token belongs to a different mailbox.")
        row.mailbox = mailbox
    except oauth.ReconnectRequired:
        row.status = "reconnect"
    db.commit()
    return row


def access_token(
    db: Session, vault: CredentialVault, client: httpx.Client, row: EmailConnection
) -> str:
    """A current access token for background reads, refreshed (and re-stored) when needed.
    Raises ``oauth.ReconnectRequired`` and marks the row when consent is gone."""
    config = oauth.configuration(vault.settings, row.provider)
    tokens = _open_tokens(db, vault, row)
    if row.expires_at <= utcnow() + timedelta(seconds=60) or row.status == "reconnect":
        if not tokens.refresh_token:
            row.status = "reconnect"
            db.commit()
            raise oauth.ReconnectRequired("This connection has no refresh token. Reconnect it.")
        try:
            tokens = oauth.refresh(client, config, tokens.refresh_token)
        except oauth.ReconnectRequired:
            row.status = "reconnect"
            db.commit()
            raise
        _store_tokens(db, vault, row, tokens)
        db.commit()
    return tokens.access_token


def disconnect(
    db: Session,
    vault: CredentialVault,
    client: httpx.Client,
    user_id: uuid.UUID,
    provider: oauth.Provider,
) -> bool:
    _owner_lock(db, user_id)
    row = _connection(db, user_id, provider)
    if row is None:
        raise ConnectionNotFound
    revoked = False
    if provider == "gmail":
        try:
            tokens = _open_tokens(db, vault, row)
            revoked = oauth.revoke_gmail(client, tokens.refresh_token or tokens.access_token)
        except VaultUnavailable:
            pass  # Local disconnect is still available if the vault key was lost.
    db.execute(
        delete(EmailOAuthState).where(
            EmailOAuthState.user_id == user_id,
            EmailOAuthState.provider == provider,
        )
    )
    db.delete(row)
    db.commit()
    return revoked
