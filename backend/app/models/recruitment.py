"""Recruitment mail found in a connected mailbox (M16).

Only what the inbox needs is stored: sender, a cleaned subject, a short snippet, the
category, extracted deadlines and the provider's own link. Message bodies are read for
classification in memory and never stored, logged or sent to an AI provider.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class RecruitmentMessage(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "recruitment_messages"
    __table_args__ = (
        UniqueConstraint("connection_id", "provider_message_id"),
        Index("ix_recruitment_messages_user_received", "user_id", "received_at"),
    )

    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_connections.id", ondelete="CASCADE"), index=True
    )
    provider_message_id: Mapped[str] = mapped_column(String(200))
    sender: Mapped[str] = mapped_column(String(320))
    sender_domain: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(300))
    snippet: Mapped[str] = mapped_column(String(300), default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # application_received | assessment | interview | offer | rejection | action_required
    category: Mapped[str] = mapped_column(String(24))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    company: Mapped[str | None] = mapped_column(String(200))
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), index=True
    )
    deadlines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    suspicious: Mapped[bool] = mapped_column(Boolean, default=False)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    web_link: Mapped[str | None] = mapped_column(String(1000))
    status_applied: Mapped[str | None] = mapped_column(String(20))  # outcome it set, if any
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
