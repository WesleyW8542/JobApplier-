"""Recruitment inbox: opt-in mailbox sync, classification, application linking, deadlines.

Sync reads only recent mail (14 days on the first run, then since the last sync) through the
read-only token. Each message is classified in memory; recruitment mail is stored as a
summary and everything else is dropped. A clear, non-suspicious message about exactly one
of the user's applications updates that application's hiring outcome; anything unclear is
left for the user to link in the inbox (D30).
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.base import utcnow
from app.models.email import EmailConnection
from app.models.jobs import Job
from app.models.recruitment import RecruitmentMessage
from app.services.applications import states
from app.services.automation import queue
from app.services.credentials.vault import CredentialVault, VaultUnavailable
from app.services.email import connections, oauth
from app.services.recruitment import classify, mail

FIRST_SYNC = timedelta(days=14)
OVERLAP = timedelta(minutes=10)
SYNC_EVERY = timedelta(hours=1)
APPLY_CONFIDENCE = 0.75


class SyncError(Exception):
    """A mailbox couldn't be read. The message is safe to show."""


class NotFound(Exception):
    pass


@dataclass
class SyncResult:
    fetched: int = 0
    stored: int = 0
    linked: int = 0
    status_updates: int = 0
    suspicious: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "fetched": self.fetched,
            "stored": self.stored,
            "linked": self.linked,
            "status_updates": self.status_updates,
            "suspicious": self.suspicious,
            "errors": self.errors,
        }


def _connection(db: Session, user_id: uuid.UUID, provider: str) -> EmailConnection:
    row = db.scalar(
        select(EmailConnection).where(
            EmailConnection.user_id == user_id, EmailConnection.provider == provider
        )
    )
    if row is None:
        raise NotFound
    return row


def list_connections(db: Session, user_id: uuid.UUID) -> list[EmailConnection]:
    return list(
        db.scalars(
            select(EmailConnection)
            .where(EmailConnection.user_id == user_id)
            .order_by(EmailConnection.provider)
        )
    )


def set_tracking(db: Session, user_id: uuid.UUID, provider: str, enabled: bool) -> EmailConnection:
    row = _connection(db, user_id, provider)
    row.tracking_enabled = enabled
    if not enabled:
        row.last_sync_error = None
    db.commit()
    return row


def _candidates(db: Session, user_id: uuid.UUID) -> list[classify.Candidate]:
    rows = db.execute(
        select(Application.id, Job.company, Job.title)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user_id)
    ).all()
    return [classify.Candidate(r.id, r.company, r.title) for r in rows]


def _apply_status(
    db: Session, user_id: uuid.UUID, application_id, status: str, at: datetime
) -> bool:
    app = db.scalar(
        select(Application).where(Application.id == application_id, Application.user_id == user_id)
    )
    if app is None:
        return False
    if app.recruitment_updated_at is not None and at < app.recruitment_updated_at:
        return False  # an older message never overrides a newer outcome
    app.recruitment_status, app.recruitment_updated_at = status, at
    _confirm_by_mail(db, app, status, at)
    return True


def _confirm_by_mail(db: Session, app: Application, status: str, at: datetime) -> None:
    """An employer's "we received your application", sent after Submit was pressed, settles
    a submission whose confirmation page never showed."""
    if status != "applied" or app.status != states.Status.SUBMISSION_UNVERIFIED:
        return
    pressed = states.pressed_at(db, app)
    if pressed is not None and at >= pressed:
        states.mark_submitted(db, app, evidence="The employer's confirmation email arrived.", at=at)


def _store(
    db: Session, row: EmailConnection, message: mail.MailMessage, candidates, result: SyncResult
) -> None:
    exists = db.scalar(
        select(RecruitmentMessage.id).where(
            RecruitmentMessage.connection_id == row.id,
            RecruitmentMessage.provider_message_id == message.provider_message_id,
        )
    )
    if exists is not None:
        return
    domain = message.sender.rpartition("@")[2]
    reading = classify.read(domain, message.subject, message.body, message.received_at)
    if reading is None:
        return  # not recruitment mail (or a verification code): nothing is kept
    match = classify.match_application(
        candidates, message.sender_name, domain, message.subject, message.body
    )
    record = RecruitmentMessage(
        user_id=row.user_id,
        connection_id=row.id,
        provider_message_id=message.provider_message_id,
        sender=classify.clean(message.sender, 320),
        sender_domain=classify.clean(domain, 255),
        subject=classify.clean(message.subject, 300) or "(no subject)",
        snippet=classify.clean(message.body, 300),
        received_at=message.received_at,
        category=reading.category,
        confidence=reading.confidence,
        company=classify.clean(match.company, 200)
        if match
        else (classify.sender_company(message.sender_name, domain)),
        application_id=match.application_id if match else None,
        deadlines=reading.deadlines,
        suspicious=reading.suspicious,
        flags=reading.flags,
        web_link=message.web_link,
    )
    status = classify.STATUS_FOR.get(reading.category)
    if (
        match
        and status
        and not reading.suspicious
        and reading.confidence >= APPLY_CONFIDENCE
        and _apply_status(db, row.user_id, match.application_id, status, message.received_at)
    ):
        record.status_applied = status
        result.status_updates += 1
    db.add(record)
    result.stored += 1
    result.linked += match is not None
    result.suspicious += reading.suspicious


def sync_connection(
    db: Session, vault: CredentialVault, client: httpx.Client, row: EmailConnection
) -> SyncResult:
    result = SyncResult()
    started = utcnow()
    try:
        token = connections.access_token(db, vault, client, row)
        after = started - FIRST_SYNC
        if row.last_synced_at is not None:
            after = max(after, row.last_synced_at - OVERLAP)
        messages = mail.fetch(client, row.provider, token, after)
    except (mail.MailFetchError, oauth.OAuthError, VaultUnavailable) as exc:
        db.rollback()
        row.last_sync_error = str(exc)[:300]
        db.commit()
        raise SyncError(str(exc)) from exc
    result.fetched = len(messages)
    candidates = _candidates(db, row.user_id)
    for message in sorted(messages, key=lambda m: m.received_at):
        _store(db, row, message, candidates, result)
    row.last_synced_at, row.last_sync_error = started, None
    db.commit()
    return result


def sync_user(
    db: Session, vault: CredentialVault, client: httpx.Client, user_id: uuid.UUID
) -> SyncResult:
    total = SyncResult()
    rows = [r for r in list_connections(db, user_id) if r.tracking_enabled]
    for row in rows:
        try:
            part = sync_connection(db, vault, client, row)
        except SyncError as exc:
            total.errors.append(f"{row.provider}: {exc}")
            continue
        for name in ("fetched", "stored", "linked", "status_updates", "suspicious"):
            setattr(total, name, getattr(total, name) + getattr(part, name))
    return total


def tick(db: Session, at: datetime | None = None) -> int:
    """Queue an hourly sync for every user with a tracked, connected mailbox."""
    at = at or queue.now()
    users = db.scalars(
        select(EmailConnection.user_id)
        .where(
            EmailConnection.tracking_enabled.is_(True),
            EmailConnection.status == "connected",
            (EmailConnection.last_synced_at.is_(None))
            | (EmailConnection.last_synced_at <= at - SYNC_EVERY),
        )
        .distinct()
    ).all()
    slot = int(at.timestamp() // SYNC_EVERY.total_seconds())
    queued = sum(queue.enqueue(db, uid, "email_sync", f"mail:{uid}:{slot}") for uid in users)
    db.commit()
    return queued


# --- inbox ---------------------------------------------------------------------------


def list_messages(
    db: Session,
    user_id: uuid.UUID,
    *,
    category: str | None = None,
    unreviewed_only: bool = False,
    application_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[RecruitmentMessage]:
    query = select(RecruitmentMessage).where(RecruitmentMessage.user_id == user_id)
    if category:
        query = query.where(RecruitmentMessage.category == category)
    if unreviewed_only:
        query = query.where(RecruitmentMessage.reviewed.is_(False))
    if application_id:
        query = query.where(RecruitmentMessage.application_id == application_id)
    urgent_first = case((RecruitmentMessage.category.in_(classify.URGENT), 0), else_=1)
    return list(
        db.scalars(
            query.order_by(
                RecruitmentMessage.reviewed,
                urgent_first,
                RecruitmentMessage.received_at.desc(),
                RecruitmentMessage.id,
            )
            .limit(limit)
            .offset(offset)
        )
    )


def update_message(
    db: Session, user_id: uuid.UUID, message_id: uuid.UUID, changes: dict[str, Any]
) -> RecruitmentMessage:
    record = db.scalar(
        select(RecruitmentMessage).where(
            RecruitmentMessage.id == message_id, RecruitmentMessage.user_id == user_id
        )
    )
    if record is None:
        raise NotFound
    relinked = False
    if "application_id" in changes:
        target = changes["application_id"]
        if target is not None and not db.scalar(
            select(Application.id).where(Application.id == target, Application.user_id == user_id)
        ):
            raise NotFound
        relinked = record.application_id != target
        record.application_id = target
    if "category" in changes and changes["category"] != record.category:
        record.category = changes["category"]
        record.confidence = 1.0  # the user said so
        relinked = True
    if "reviewed" in changes:
        record.reviewed = changes["reviewed"]
    status = classify.STATUS_FOR.get(record.category)
    if relinked and record.application_id and status:
        # A user correction is trusted, even for mail flagged as suspicious.
        app = db.scalar(select(Application).where(Application.id == record.application_id))
        app.recruitment_status, app.recruitment_updated_at = status, record.received_at
        _confirm_by_mail(db, app, status, record.received_at)
        record.status_applied = status
    db.commit()
    return record


def clear_messages(db: Session, user_id: uuid.UUID) -> int:
    count = db.execute(
        delete(RecruitmentMessage).where(RecruitmentMessage.user_id == user_id)
    ).rowcount
    db.commit()
    return count


def upcoming_deadlines(
    db: Session, user_id: uuid.UUID, *, days: int = 14, today: date | None = None
) -> list[dict[str, Any]]:
    today = today or utcnow().date()
    rows = db.scalars(
        select(RecruitmentMessage).where(
            RecruitmentMessage.user_id == user_id,
            RecruitmentMessage.deadlines != [],
            RecruitmentMessage.suspicious.is_(False),
            RecruitmentMessage.received_at >= utcnow() - timedelta(days=200),
        )
    ).all()
    items = []
    for record in rows:
        for d in record.deadlines:
            when = date.fromisoformat(d["date"])
            if today <= when <= today + timedelta(days=days):
                items.append(
                    {
                        "message_id": record.id,
                        "company": record.company,
                        "category": record.category,
                        "date": when,
                        "context": d["context"],
                        "application_id": record.application_id,
                    }
                )
    return sorted(items, key=lambda i: (i["date"], str(i["message_id"])))


def unreviewed_count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(RecruitmentMessage)
            .where(RecruitmentMessage.user_id == user_id, RecruitmentMessage.reviewed.is_(False))
        )
        or 0
    )
