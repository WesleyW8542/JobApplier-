"""A small durable task queue on Postgres (decision D3).

Claiming uses ``SELECT ... FOR UPDATE SKIP LOCKED`` so several workers never take the same
task. A claimed task carries a lease; if the worker dies, the lease expires and the task is
requeued (or failed once it has used its attempts). Enqueueing is idempotent through a
unique key, so a scheduler that ticks twice, or a retried API call, can't duplicate work.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.automation import AutomationSettings, TaskRun

MAX_BACKOFF = timedelta(hours=1)
# Reports only read and summarise, so the per-user automation pause doesn't hold them (the
# global AUTOMATION_PAUSED switch still stops everything).
NOTIFY_KINDS = ("daily_report", "urgent_alert")


def now() -> datetime:
    return datetime.now(UTC)


def enqueue(
    db: Session,
    user_id: uuid.UUID,
    kind: str,
    key: str,
    *,
    payload: dict[str, Any] | None = None,
    run_at: datetime | None = None,
    max_attempts: int = 3,
) -> bool:
    """Queue a task unless one with the same key exists. Returns True if it was added."""
    added = db.scalar(
        insert(TaskRun)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            kind=kind,
            idempotency_key=key[:200],
            state="queued",
            attempts=0,
            max_attempts=max_attempts,
            scheduled_for=run_at or now(),
            payload=payload or {},
        )
        .on_conflict_do_nothing(index_elements=[TaskRun.idempotency_key])
        .returning(TaskRun.id)
    )
    return added is not None


def _user_paused():
    return exists().where(
        AutomationSettings.user_id == TaskRun.user_id, AutomationSettings.paused.is_(True)
    )


def claim(db: Session, lease_seconds: int) -> TaskRun | None:
    """Take the oldest due task of a user who isn't paused, and commit the claim."""
    task = db.scalar(
        select(TaskRun)
        .where(
            TaskRun.state == "queued",
            TaskRun.scheduled_for <= now(),
            or_(~_user_paused(), TaskRun.kind.in_(NOTIFY_KINDS)),
        )
        .order_by(TaskRun.scheduled_for, TaskRun.created_at)
        .limit(1)
        .with_for_update(skip_locked=True, of=TaskRun)
    )
    if task is None:
        db.rollback()
        return None
    task.state = "running"
    task.attempts += 1
    task.started_at = now()
    task.lease_expires_at = now() + timedelta(seconds=lease_seconds)
    db.commit()
    return task


def complete(db: Session, task: TaskRun, result: dict[str, Any]) -> None:
    task.state, task.result, task.last_error = "succeeded", result, None
    task.finished_at, task.lease_expires_at = now(), None
    db.commit()


def fail(db: Session, task: TaskRun, message: str, *, retry: bool) -> None:
    """Retry with exponential backoff while attempts remain; otherwise mark failed."""
    task.last_error = message[:300]
    task.lease_expires_at = None
    if retry and task.attempts < task.max_attempts:
        task.state = "queued"
        delay = min(timedelta(minutes=2**task.attempts), MAX_BACKOFF)
        task.scheduled_for = now() + delay
    else:
        task.state, task.finished_at = "failed", now()
    db.commit()


def recover_expired(db: Session) -> int:
    """Requeue tasks whose worker stopped mid-run; fail those out of attempts."""
    stale = list(
        db.scalars(
            select(TaskRun)
            .where(TaskRun.state == "running", TaskRun.lease_expires_at < now())
            .with_for_update(skip_locked=True)
        )
    )
    for task in stale:
        task.lease_expires_at = None
        task.last_error = "The worker stopped while this task was running."
        if task.attempts < task.max_attempts:
            task.state, task.scheduled_for = "queued", now()
        else:
            task.state, task.finished_at = "failed", now()
    db.commit()
    return len(stale)


def cancel_queued(db: Session, user_id: uuid.UUID) -> int:
    count = db.execute(
        update(TaskRun)
        .where(
            TaskRun.user_id == user_id,
            TaskRun.state == "queued",
            # A submission the user approved outlives turning automation off.
            TaskRun.kind.not_in((*NOTIFY_KINDS, "submit_application")),
        )
        .values(state="cancelled", finished_at=now(), last_error="Cancelled by the user.")
    ).rowcount
    db.commit()
    return count


def count_today(db: Session, user_id: uuid.UUID, kind: str) -> int:
    """Tasks of a kind created since midnight UTC (cancelled ones don't count)."""
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.scalar(
            select(func.count())
            .select_from(TaskRun)
            .where(
                TaskRun.user_id == user_id,
                TaskRun.kind == kind,
                TaskRun.created_at >= start,
                TaskRun.state != "cancelled",
            )
        )
        or 0
    )
