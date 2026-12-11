"""Owner-bound envelope encryption using the Windows key store or an explicit key."""

import base64
import hashlib
import secrets
import sys
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Environment, Settings
from app.core.crypto import SecretBox, SecretsKeyError, _decode_key
from app.models.credential import VaultKey


class VaultUnavailable(Exception):
    """The vault key is unavailable or cannot decrypt the stored user key."""


def _encode(key: bytes) -> str:
    return base64.b64encode(key).decode("ascii")


class CredentialVault:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _master(self, db: Session, *, create: bool) -> SecretBox:
        key = self.settings.vault_master_key
        if key is None and self.settings.environment is Environment.TEST:
            key = self.settings.secrets_key
        if key is not None:
            try:
                return SecretBox(_decode_key(key.get_secret_value()))
            except SecretsKeyError as exc:
                raise VaultUnavailable("Configure a valid VAULT_MASTER_KEY.") from exc

        if sys.platform != "win32" or self.settings.environment is Environment.PRODUCTION:
            raise VaultUnavailable("Configure VAULT_MASTER_KEY to use the credential vault.")

        from keyring.backends.Windows import WinVaultKeyring
        from keyring.errors import KeyringError

        url = db.get_bind().url
        identity = f"{url.host}:{url.port or 5432}/{url.database}"
        name = hashlib.sha256(identity.encode()).hexdigest()[:16]
        backend = WinVaultKeyring()
        try:
            raw = backend.get_password("JobApplier Vault", name)
            if raw is None and create:
                # Serialize initialization across processes for this database.
                db.execute(select(func.pg_advisory_xact_lock(1_016_832_110)))
                raw = backend.get_password("JobApplier Vault", name)
                if raw is None and not db.scalar(select(select(VaultKey.user_id).exists())):
                    raw = _encode(secrets.token_bytes(32))
                    backend.set_password("JobApplier Vault", name, raw)
            if raw is None:
                raise VaultUnavailable("The Windows Credential Manager vault key is unavailable.")
            return SecretBox(_decode_key(raw))
        except (KeyringError, OSError, SecretsKeyError) as exc:
            raise VaultUnavailable(
                "Could not open the Windows Credential Manager vault key."
            ) from exc

    def for_user(self, db: Session, user_id: uuid.UUID, *, create: bool = False) -> SecretBox:
        wrapped = db.scalar(select(VaultKey.wrapped_key).where(VaultKey.user_id == user_id))
        master = self._master(db, create=create and wrapped is None)
        if wrapped is None:
            if not create:
                raise VaultUnavailable("The user vault key is unavailable.")
            wrapped = master.encrypt(
                _encode(secrets.token_bytes(32)), user_id=user_id, purpose="dek"
            )
            db.execute(
                insert(VaultKey)
                .values(user_id=user_id, wrapped_key=wrapped)
                .on_conflict_do_nothing(index_elements=[VaultKey.user_id])
            )
            wrapped = db.scalar(select(VaultKey.wrapped_key).where(VaultKey.user_id == user_id))

        from app.core.crypto import DecryptionError

        try:
            raw = master.decrypt(wrapped, user_id=user_id, purpose="dek")
            return SecretBox(_decode_key(raw))
        except (DecryptionError, SecretsKeyError) as exc:
            raise VaultUnavailable("The stored vault key cannot be opened.") from exc
