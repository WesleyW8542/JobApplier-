"""Private application drafts and their dry-run history."""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey, utcnow


class Application(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id"),
        # One application per posting, even when several job rows list it (M20).
        Index(
            "uq_applications_user_posting",
            "user_id",
            "posting_key",
            unique=True,
            postgresql_where=text("posting_key IS NOT NULL"),
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    # See app.services.applications.states: changed only through states.move.
    status: Mapped[str] = mapped_column(String(24), default="draft")
    # The posting's identity: system, company board and posting or requisition id.
    posting_key: Mapped[str | None] = mapped_column(String(300))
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
    # What showed the submission arrived: the employer's confirmation text, a confirmation
    # email, or the user's own word (M20).
    confirmation_evidence: Mapped[str | None] = mapped_column(String(300))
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
