"""Background automation: per-user settings, a durable Postgres task queue, worker liveness."""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey, utcnow


class AutomationSettings(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "automation_settings"
    __table_args__ = (UniqueConstraint("user_id"),)

    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)  # emergency pause
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovery_interval_minutes: Mapped[int] = mapped_column(Integer, default=360)
    auto_ai_score: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_daily_limit: Mapped[int] = mapped_column(Integer, default=10)
    prepare_drafts: Mapped[bool] = mapped_column(Boolean, default=False)
    application_instructions: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    drafts_daily_limit: Mapped[int] = mapped_column(Integer, default=5)
    next_discovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # dry_run | review | autonomous (M17). Changing it needs a recent password check.
    operating_mode: Mapped[str] = mapped_column(
        String(12), default="dry_run", server_default="dry_run"
    )
    submissions_daily_limit: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    live_autonomous_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    mode_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskRun(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    """One unit of background work. The idempotency key makes enqueueing safe to repeat."""

    __tablename__ = "task_runs"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        Index("ix_task_runs_claim", "state", "scheduled_for"),
        Index("ix_task_runs_user_created", "user_id", "created_at"),
    )

    kind: Mapped[str] = mapped_column(String(30))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    # queued | running | succeeded | failed | cancelled
    state: Mapped[str] = mapped_column(String(12), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_error: Mapped[str | None] = mapped_column(String(300))  # safe to show the user


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
