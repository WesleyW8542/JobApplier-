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
    live_preview_signature: Mapped[str | None] = mapped_column(String(64))
    screenshot: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    missing_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    resume_attached: Mapped[bool] = mapped_column(default=False)
    # Hiring outcome learned from recruitment mail (M16), separate from the draft status:
    # applied | assessment | interview | offer | rejected
    recruitment_status: Mapped[str | None] = mapped_column(String(20))
    recruitment_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Submission (M17). practice = a local copy of the employer's form; employer = the
    # real system, only when the server owner has set EMPLOYER_SUBMISSION.
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_by: Mapped[str | None] = mapped_column(String(12))  # user | automation
    submission_target: Mapped[str | None] = mapped_column(String(12))  # practice | employer
    confirmation_ref: Mapped[str | None] = mapped_column(String(64))
    # The employer's application system: greenhouse | lever | ashby | workday (None: other).
    ats_kind: Mapped[str | None] = mapped_column(String(16))
    # A short message safe to show, e.g. why a run stopped. Never page text sent to AI.
    status_detail: Mapped[str | None] = mapped_column(String(300))
    # Why the user must step in: security_check | captcha | verify_email | sign_in
    action_reason: Mapped[str | None] = mapped_column(String(24))
    # What was filled into each question on the last run: [{label, answer, source}].
    # The user's own data, private like the screenshot.
    form_summary: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )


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
