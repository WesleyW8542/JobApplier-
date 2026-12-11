"""Credential export and import on top of the vault.

Import is two calls on the same file: preview (what would happen to each entry) and import
(the entries the user selected). Nothing from the file is stored between the two calls, so
an abandoned preview leaves no plaintext behind. Every export and import is audited per
account; audit rows never contain secrets.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session, undefer

from app.models.credential import CareerAccount
from app.services.credentials import backup, formats, service
from app.services.credentials.schemas import AccountIn
from app.services.credentials.vault import CredentialVault, VaultUnavailable


def _rows(db: Session, user_id: uuid.UUID) -> list[CareerAccount]:
    return list(
        db.scalars(
            service._scope(user_id)
            .options(undefer(CareerAccount.credential_ciphertext))
            .order_by(CareerAccount.company, CareerAccount.id)
        )
    )


def _plain_rows(
    db: Session, vault: CredentialVault, user_id: uuid.UUID, action: str
) -> list[formats.ExportRow]:
    rows = _rows(db, user_id)
    if not rows:
        raise service.AccountConflict("There are no saved logins to export.")
    box = vault.for_user(db, user_id)
    out = []
    for account in rows:
        cred = service._open(box, account)
        out.append(formats.ExportRow(account.company, account.domain, cred.username, cred.password))
        service.record(db, account, action)
    db.commit()
    return out


def export_backup(
    db: Session, vault: CredentialVault, user_id: uuid.UUID, passphrase: str
) -> bytes:
    if len(passphrase) < backup.MIN_PASSPHRASE:
        raise backup.BackupError(
            f"Use a backup passphrase of at least {backup.MIN_PASSPHRASE} characters."
        )
    rows = _plain_rows(db, vault, user_id, "exported_backup")
    payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "accounts": [r.__dict__ for r in rows],
    }
    return backup.seal(payload, passphrase)


def export_csv(db: Session, vault: CredentialVault, user_id: uuid.UUID, flavor: str) -> str:
    return formats.to_csv(_plain_rows(db, vault, user_id, "exported_csv"), flavor)


def mask(username: str) -> str:
    name, at, domain = username.partition("@")
    shown = name[:1] + "•" * max(2, min(len(name) - 1, 6))
    return f"{shown}@{domain}" if at else shown


@dataclass
class PreviewEntry:
    index: int
    company: str
    domain: str
    username: str  # masked
    status: str  # new | duplicate | invalid
    reason: str | None = None


def _existing_digests(db: Session, vault: CredentialVault, user_id: uuid.UUID):
    rows = _rows(db, user_id)
    if not rows:
        return None, set()
    box = vault.for_user(db, user_id)
    return box, {(r.domain, r.username_digest) for r in rows}


def preview(
    db: Session, vault: CredentialVault, user_id: uuid.UUID, data: bytes, passphrase: str | None
) -> tuple[str, list[PreviewEntry]]:
    parsed = formats.parse(data, passphrase)
    return parsed.format, _classify(db, vault, user_id, parsed)


def _classify(
    db: Session, vault: CredentialVault, user_id: uuid.UUID, parsed: formats.Parsed
) -> list[PreviewEntry]:
    box, existing = _existing_digests(db, vault, user_id)
    entries: list[PreviewEntry] = []
    seen: set[tuple[str, str]] = set()
    for c in parsed.candidates:
        key = (c.domain, c.username.casefold())
        dup = key in seen
        if not dup and box is not None:
            digest = box.fingerprint(c.username.casefold(), purpose=f"career-user:{c.domain}")
            dup = (c.domain, digest) in existing
        seen.add(key)
        entries.append(
            PreviewEntry(
                c.index,
                c.company,
                c.domain,
                mask(c.username),
                "duplicate" if dup else "new",
                "Already saved, or repeated in this file." if dup else None,
            )
        )
    entries += [
        PreviewEntry(r.index, r.title, "", "", "invalid", r.reason) for r in parsed.rejected
    ]
    entries.sort(key=lambda e: e.index)
    return entries


def import_selected(
    db: Session,
    vault: CredentialVault,
    user_id: uuid.UUID,
    data: bytes,
    passphrase: str | None,
    selected: set[int],
) -> tuple[int, int]:
    """All selected new entries are saved in one transaction, or none are."""
    parsed = formats.parse(data, passphrase)
    entries = _classify(db, vault, user_id, parsed)
    wanted = {e.index for e in entries if e.status == "new" and e.index in selected}
    to_save = [c for c in parsed.candidates if c.index in wanted]
    if not to_save:
        raise service.AccountConflict("Select at least one new login to import.")
    try:
        for c in to_save:
            account = service.create_account(
                db,
                vault,
                user_id,
                AccountIn(
                    domain=c.domain, company=c.company, username=c.username, password=c.password
                ),
                commit=False,
            )
            service.record(db, account, "imported")
        db.commit()
    except (service.AccountConflict, VaultUnavailable):
        db.rollback()
        raise
    return len(to_save), len(selected) - len(to_save)
