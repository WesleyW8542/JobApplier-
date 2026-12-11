"""Coordinate explicit practice registration, verification and encrypted session reuse."""

import json
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import DecryptionError
from app.models.base import utcnow
from app.models.credential import CareerAccount
from app.models.portal import PortalSession
from app.models.user import User
from app.services.authentication.browser import run_practice
from app.services.authentication.practice_site import DOMAIN, PracticePortals, practice_email
from app.services.credentials import service as credentials
from app.services.credentials.schemas import AccountIn, CredentialOut
from app.services.credentials.vault import CredentialVault


class PracticeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorize_registration: bool = False


class PracticeOut(BaseModel):
    status: str
    account_id: uuid.UUID | None = None
    expires_at: datetime | None = None


def _session(db: Session, user_id: uuid.UUID) -> PortalSession | None:
    return db.scalar(
        select(PortalSession).where(
            PortalSession.user_id == user_id,
            PortalSession.domain == DOMAIN,
        )
    )


def _view(record: PortalSession | None) -> PracticeOut:
    if record is None:
        return PracticeOut(status="not_started")
    status = record.status
    if status in {"signed_in", "reused"} and (
        record.expires_at is None or record.expires_at <= utcnow()
    ):
        status = "expired"
    return PracticeOut(status=status, account_id=record.account_id, expires_at=record.expires_at)


def read(db: Session, user_id: uuid.UUID) -> PracticeOut:
    return _view(_session(db, user_id))


def run(
    db: Session,
    vault: CredentialVault,
    portals: PracticePortals,
    user_id: uuid.UUID,
    body: PracticeIn,
) -> PracticeOut:
    # Serialize the same user's practice requests and vault mutations.
    db.execute(select(User.id).where(User.id == user_id).with_for_update())
    row = _session(db, user_id)
    if row is None:
        row = PortalSession(
            id=uuid.uuid4(),
            user_id=user_id,
            domain=DOMAIN,
            status="not_started",
        )
        db.add(row)
    account: CareerAccount | None = None
    if row.account_id is not None:
        try:
            account = credentials.get_account(db, user_id, row.account_id)
        except credentials.AccountNotFound:
            row.account_id = None

    state = None
    if (
        account
        and account.status == "active"
        and row.expires_at
        and row.expires_at > utcnow()
        and row.state_ciphertext
    ):
        try:
            state = json.loads(
                vault.for_user(db, user_id).decrypt(
                    row.state_ciphertext,
                    user_id=user_id,
                    purpose=f"portal-session:{row.id}",
                )
            )
        except (DecryptionError, ValueError):
            pass

    def credential_for(step: str) -> CredentialOut | None:
        nonlocal account
        if account is None and step == "register":
            account = credentials.create_account(
                db,
                vault,
                user_id,
                AccountIn(
                    domain=DOMAIN, company="Practice Portal", username=practice_email(user_id)
                ),
                status="needs_verification",
                commit=False,
            )
            row.account_id = account.id
        if account is None:
            return None
        try:
            return credentials.open_for_portal(db, vault, user_id, account.id, domain=DOMAIN)
        except credentials.AccountConflict:
            return None

    portal = portals.for_user(user_id)
    result = run_practice(portal, state, credential_for, body.authorize_registration)
    row.status = result.status
    if result.state is not None and portal.session_expires is not None:
        row.state_ciphertext = vault.for_user(db, user_id).encrypt(
            json.dumps(result.state),
            user_id=user_id,
            purpose=f"portal-session:{row.id}",
        )
        row.expires_at = portal.session_expires
        if account:
            account.status = "active"
            credentials.record(
                db,
                account,
                "practice_reused" if result.status == "reused" else "practice_signed_in",
            )
    else:
        row.state_ciphertext = None
        row.expires_at = None
        if account and result.status in {"awaiting_verification", "needs_attention"}:
            account.status = (
                "needs_verification"
                if result.status == "awaiting_verification"
                else "needs_attention"
            )
    db.commit()
    return _view(row)
