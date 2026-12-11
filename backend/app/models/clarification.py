import uuid

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class Clarification(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "clarifications"
    __table_args__ = (UniqueConstraint("application_id", "question_key"),)

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str] = mapped_column(Text)
    question_key: Mapped[str] = mapped_column(String(64))
    sensitive: Mapped[bool]
    status: Mapped[str] = mapped_column(String(16), default="pending")
    reason: Mapped[str] = mapped_column(String(24))
    suggestion: Mapped[str | None] = mapped_column(Text)
    citations: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list)
    approved_answer: Mapped[str | None] = mapped_column(Text)
    answer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("answers.id", ondelete="SET NULL")
    )
