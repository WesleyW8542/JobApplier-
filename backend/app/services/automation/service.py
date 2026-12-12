"""Automation settings, the scheduler tick, task history and worker status."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.automation import AutomationSettings, TaskRun, WorkerHeartbeat
from app.models.jobs import JobSource
from app.services.automation import queue
from app.services.automation.schemas import AutomationSettingsIn

WORKER_ONLINE_WINDOW = timedelta(seconds=90)


def get_settings(db: Session, user_id: uuid.UUID, *, lock: bool = False) -> AutomationSettings:
    query = select(AutomationSettings).where(AutomationSettings.user_id == user_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    prefs = db.scalar(query)
    if prefs is None:
        db.execute(
            insert(AutomationSettings)
            .values(id=uuid.uuid4(), user_id=user_id)
            .on_conflict_do_nothing(index_elements=[AutomationSettings.user_id])
        )
        db.commit()
        prefs = db.scalars(query).one()
    return prefs


def update_settings(
    db: Session, user_id: uuid.UUID, data: AutomationSettingsIn
) -> AutomationSettings:
    prefs = get_settings(db, user_id)
    was_enabled, old_interval = prefs.enabled, prefs.discovery_interval_minutes
    for field, value in data.model_dump().items():
        setattr(prefs, field, value)
    if prefs.enabled and (not was_enabled or old_interval != prefs.discovery_interval_minutes):
        prefs.next_discovery_at = queue.now()  # first run soon after turning it on
    db.commit()
    if was_enabled and not prefs.enabled:
        queue.cancel_queued(db, user_id)
    return prefs


AUTO_APPLY_MINUTES = 10

MODE_RANK = {"dry_run": 0, "review": 1, "autonomous": 2}


class ModeNotAllowed(Exception):
    """Safe to show."""


def effective_mode(prefs: AutomationSettings, ceiling: str, *, live: bool = False) -> str:
    """The user's mode, capped by the server and by live submission approval."""
    if live and not prefs.live_autonomous_approved:
        ceiling = min(ceiling, "review", key=MODE_RANK.__getitem__)
    return min(prefs.operating_mode, ceiling, key=MODE_RANK.__getitem__)


def next_review_application(
    db: Session, user_id: uuid.UUID, *, live: bool = False
) -> uuid.UUID | None:
    return db.scalar(
        select(Application.id)
        .where(
            Application.user_id == user_id,
            Application.status == "preview_ready",
            Application.submitted_at.is_(None),
            Application.missing_fields == [],
            Application.live_preview_signature.is_not(None)
            if live
            else Application.live_preview_signature.is_(None),
        )
        .order_by(Application.updated_at.desc(), Application.id)
        .limit(1)
    )


def set_mode(
    db: Session,
    user_id: uuid.UUID,
    mode: str,
    ceiling: str,
    *,
    acknowledged: bool,
    live: bool = False,
) -> AutomationSettings:
    if MODE_RANK[mode] > MODE_RANK[ceiling]:
        raise ModeNotAllowed(f"This server allows modes up to {ceiling.replace('_', ' ')}.")
    if mode == "autonomous" and not acknowledged:
        raise ModeNotAllowed("Confirm that eligible drafts may be submitted without asking.")
    prefs = get_settings(db, user_id)
    if prefs.operating_mode != mode:
        prefs.operating_mode, prefs.mode_changed_at = mode, queue.now()
    prefs.live_autonomous_approved = live and mode == "autonomous"
    db.commit()
    return prefs


def set_paused(db: Session, user_id: uuid.UUID, paused: bool) -> AutomationSettings:
    """Emergency pause: queued work stays put but isn't claimed; running tasks stop at
    their next step."""
    prefs = get_settings(db, user_id)
    prefs.paused = paused
    prefs.paused_at = queue.now() if paused else None
    db.commit()
    return prefs


def run_now(db: Session, user_id: uuid.UUID) -> bool:
    prefs = get_settings(db, user_id)
    if prefs.paused:
        return False
    # One manual run per minute at most, by key.
    slot = queue.now().strftime("%Y%m%d%H%M")
    added = queue.enqueue(db, user_id, "discover", f"discover:manual:{user_id}:{slot}")
    if added and prefs.enabled:
        # A manual run counts as the scheduled one: don't queue a second right behind it.
        prefs.next_discovery_at = queue.now() + timedelta(minutes=prefs.discovery_interval_minutes)
    db.commit()
    return added


def save_instructions(db: Session, user_id: uuid.UUID, instructions: list[str]) -> None:
    prefs = get_settings(db, user_id, lock=True)
    prefs.application_instructions = instructions
    db.commit()


def start_applying(
    db: Session, user_id: uuid.UUID, ceiling: str, instructions: list[str], *, live: bool = False
) -> bool:
    prefs = get_settings(db, user_id, lock=True)
    if prefs.paused:
        raise ModeNotAllowed("Automation is paused. Resume it before starting.")
    if effective_mode(prefs, ceiling, live=live) == "dry_run":
        raise ModeNotAllowed("Save Review or Autonomous mode first.")
    if prefs.drafts_daily_limit == 0:
        raise ModeNotAllowed("Set a daily draft limit above zero first.")
    if not db.scalar(
        select(JobSource.id)
        .where(JobSource.user_id == user_id, JobSource.enabled.is_(True))
        .limit(1)
    ):
        raise ModeNotAllowed("Follow a job source before starting.")
    prefs.application_instructions = instructions
    prefs.enabled = True
    prefs.prepare_drafts = True
    # Auto-apply keeps watching: a check every 10 minutes, the shortest gap at which a
    # source is downloaded again (discovery COOLDOWN), so the lists are never hammered.
    prefs.discovery_interval_minutes = AUTO_APPLY_MINUTES
    prefs.next_discovery_at = queue.now() + timedelta(minutes=AUTO_APPLY_MINUTES)
    return run_now(db, user_id)


def stop_applying(db: Session, user_id: uuid.UUID) -> int:
    """Turn auto-apply off: no more scheduled checks, queued drafts cancelled. Submissions
    the user already approved still run. Returns how many queued tasks were cancelled."""
    prefs = get_settings(db, user_id, lock=True)
    prefs.enabled = False
    db.commit()
    return queue.cancel_queued(db, user_id)


def tick(db: Session, at: datetime | None = None) -> int:
    """Queue discovery for every enabled, unpaused user that is due. Safe to run often and
    from several workers: the key names the slot, so a slot is queued once."""
    at = at or queue.now()
    due = list(
        db.scalars(
            select(AutomationSettings)
            .where(
                AutomationSettings.enabled.is_(True),
                AutomationSettings.paused.is_(False),
                (AutomationSettings.next_discovery_at.is_(None))
                | (AutomationSettings.next_discovery_at <= at),
            )
            .with_for_update(skip_locked=True)
        )
    )
    queued = 0
    for prefs in due:
        minutes = prefs.discovery_interval_minutes
        slot = int(at.timestamp() // (minutes * 60))
        queued += queue.enqueue(
            db, prefs.user_id, "discover", f"discover:{prefs.user_id}:{minutes}m:{slot}"
        )
        prefs.next_discovery_at = at + timedelta(minutes=minutes)
    db.commit()
    return queued


def list_tasks(db: Session, user_id: uuid.UUID, limit: int) -> list[TaskRun]:
    return list(
        db.scalars(
            select(TaskRun)
            .where(TaskRun.user_id == user_id)
            .order_by(TaskRun.created_at.desc(), TaskRun.id)
            .limit(limit)
        )
    )


def counts(db: Session, user_id: uuid.UUID) -> dict[str, int]:
    rows = db.execute(
        select(TaskRun.state, func.count())
        .where(TaskRun.user_id == user_id)
        .group_by(TaskRun.state)
    ).all()
    return {state: n for state, n in rows}


def worker_last_seen(db: Session) -> datetime | None:
    return db.scalar(select(func.max(WorkerHeartbeat.seen_at)))


def worker_online(db: Session) -> bool:
    seen = worker_last_seen(db)
    return seen is not None and queue.now() - seen <= WORKER_ONLINE_WINDOW


def heartbeat(db: Session, worker_id: str) -> None:
    db.execute(
        insert(WorkerHeartbeat)
        .values(worker_id=worker_id, started_at=queue.now(), seen_at=queue.now())
        .on_conflict_do_update(
            index_elements=[WorkerHeartbeat.worker_id], set_={"seen_at": queue.now()}
        )
    )
    db.commit()
