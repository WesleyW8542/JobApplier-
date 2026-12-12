"""Career account persistence. Only explicitly authorized callers retrieve plaintext."""

import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.core.crypto import DecryptionError, SecretBox
from app.models.credential import CareerAccount, CredentialAudit
from app.models.user import User
from app.services.credentials.passwords import generate_password
from app.services.credentials.schemas import AccountIn, AccountUpdate, CredentialOut
from app.services.credentials.vault import CredentialVault, VaultUnavailable

_MAX_ACCOUNTS = 250


class AccountNotFound(Exception):
    pass


class AccountConflict(Exception):
    pass


def _scope(user_id: uuid.UUID):
    return select(CareerAccount).where(CareerAccount.user_id == user_id)


def list_accounts(db: Session, user_id: uuid.UUID) -> list[CareerAccount]:
    return list(db.scalars(_scope(user_id).order_by(CareerAccount.company, CareerAccount.id)))


def audit_events(db: Session, user_id: uuid.UUID, limit: int) -> list[CredentialAudit]:
    return list(
        db.scalars(
            select(CredentialAudit)
            .where(CredentialAudit.user_id == user_id)
            .order_by(CredentialAudit.created_at.desc(), CredentialAudit.id)
            .limit(limit)
        )
    )


def get_account(
    db: Session,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    *,
    lock: bool = False,
) -> CareerAccount:
    query = _scope(user_id).where(CareerAccount.id == account_id)
    account = db.scalar(query.with_for_update() if lock else query)
    if account is None:
        raise AccountNotFound
    return account


def _lock_user(db: Session, user_id: uuid.UUID) -> None:
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def record(db: Session, account: CareerAccount, action: str) -> None:
    db.add(CredentialAudit(user_id=account.user_id, account_id=account.id, action=action))


def _write(box: SecretBox, account: CareerAccount, username: str, password: str) -> None:
    account.credential_ciphertext = box.encrypt(
        json.dumps({"username": username, "password": password}),
        user_id=account.user_id,
        purpose=f"career-account:{account.id}",
    )


def _open(box: SecretBox, account: CareerAccount) -> CredentialOut:
    try:
        plaintext = box.decrypt(
            account.credential_ciphertext,
            user_id=account.user_id,
            purpose=f"career-account:{account.id}",
        )
        return CredentialOut.model_validate_json(plaintext)
    except (DecryptionError, ValueError) as exc:
        raise VaultUnavailable("The saved career credential cannot be opened.") from exc


def create_account(
    db: Session,
    vault: CredentialVault,
    user_id: uuid.UUID,
    body: AccountIn,
    *,
    status: str = "active",
    commit: bool = True,
) -> CareerAccount:
    _lock_user(db, user_id)
    box = vault.for_user(db, user_id, create=True)
    rows = list(db.scalars(_scope(user_id).options(undefer(CareerAccount.credential_ciphertext))))
    digest = box.fingerprint(body.username.casefold(), purpose=f"career-user:{body.domain}")
    if len(rows) >= _MAX_ACCOUNTS:
        raise AccountConflict(f"The vault can hold up to {_MAX_ACCOUNTS} career accounts.")
    if any(row.domain == body.domain and row.username_digest == digest for row in rows):
        raise AccountConflict("This login is already saved for that domain.")

    if body.password is not None:
        password = body.password.get_secret_value()
    else:
        used = {_open(box, row).password for row in rows}
        policy = body.password_policy
        password = generate_password(policy.length, policy.symbols)
        while password in used:
            password = generate_password(policy.length, policy.symbols)

    account = CareerAccount(
        id=uuid.uuid4(),
        user_id=user_id,
        company=body.company,
        domain=body.domain,
        username_digest=digest,
        status=status,
    )
    _write(box, account, body.username, password)
    db.add(account)
    record(db, account, "created")
    if commit:
        db.commit()
    return account


def update_account(
    db: Session,
    vault: CredentialVault,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    body: AccountUpdate,
) -> CareerAccount:
    _lock_user(db, user_id)
    account = get_account(db, user_id, account_id, lock=True)
    if body.company is not None:
        account.company = body.company
    if body.password is not None:
        box = vault.for_user(db, user_id)
        _write(box, account, _open(box, account).username, body.password.get_secret_value())
    if body.status is not None:
        account.status = body.status
    record(db, account, "updated")
    db.commit()
    return account


def open_for_portal(
    db: Session,
    vault: CredentialVault,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    *,
    domain: str,
) -> CredentialOut:
    account = get_account(db, user_id, account_id)
    if account.domain != domain or account.status not in {"active", "needs_verification"}:
        raise AccountConflict("This saved login is unavailable for that portal.")
    return _open(vault.for_user(db, user_id), account)


def reveal_account(
    db: Session,
    vault: CredentialVault,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> CredentialOut:
    account = get_account(db, user_id, account_id, lock=True)
    plaintext = _open(vault.for_user(db, user_id), account)
    record(db, account, "revealed")
    db.commit()
    return plaintext


def delete_account(db: Session, user_id: uuid.UUID, account_id: uuid.UUID) -> None:
    _lock_user(db, user_id)
    account = get_account(db, user_id, account_id, lock=True)
    record(db, account, "deleted")
    db.delete(account)
    db.commit()


# One password for every employer-site account JobApplier creates, at the user's request.
# It is a vault entry like any other, so the Accounts page shows it behind a password check.
SHARED_DOMAIN = "employer-sites.jobapplier.invalid"
SHARED_COMPANY = "Shared password for employer sites"


def shared_password(
    db: Session, vault: CredentialVault, user_id: uuid.UUID, username: str
) -> str:
    """The user's employer-site password, generated by the OS random generator once."""
    from app.services.credentials.schemas import PasswordPolicy

    box = vault.for_user(db, user_id, create=True)
    for row in db.scalars(
        _scope(user_id)
        .where(CareerAccount.domain == SHARED_DOMAIN)
        .options(undefer(CareerAccount.credential_ciphertext))
    ):
        return _open(box, row).password
    # 16 characters with a few common symbols: accepted by nearly every site's rules.
    account = create_account(
        db,
        vault,
        user_id,
        AccountIn(
            domain=SHARED_DOMAIN,
            company=SHARED_COMPANY,
            username=username,
            password_policy=PasswordPolicy(length=16, symbols="!@#$"),
        ),
    )
    return _open(box, account).password
