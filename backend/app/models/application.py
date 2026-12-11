"""Private application drafts and their dry-run history."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey, utcnow


class Application(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(24), default="draft")
    screenshot: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    missing_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    resume_attached: Mapped[bool] = mapped_column(default=False)
    # Hiring outcome learned from recruitment mail (M16), separate from the draft status:
    # applied | assessment | interview | offer | rejected
    recruitment_status: Mapped[str | None] = mapped_column(String(20))
    recruitment_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Submission (M17). Only the local practice portal is a supported target.
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_by: Mapped[str | None] = mapped_column(String(12))  # user | automation
    submission_target: Mapped[str | None] = mapped_column(String(12))  # practice
    confirmation_ref: Mapped[str | None] = mapped_column(String(64))


class ApplicationEvent(UUIDPrimaryKey, UserOwned, Base):
    __tablename__ = "application_events"
    __table_args__ = (UniqueConstraint("application_id", "request_id"),)

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow
    )
