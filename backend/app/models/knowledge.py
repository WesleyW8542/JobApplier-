"""Knowledge base files, their searchable chunks, and the reusable answer library."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey, utcnow


class KnowledgeFile(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "knowledge_files"
    __table_args__ = (UniqueConstraint("user_id", "path"),)

    path: Mapped[str] = mapped_column(String(255))  # e.g. "projects/job-tracker.md"
    content: Mapped[str] = mapped_column(Text, default="")


class KnowledgeChunk(UUIDPrimaryKey, UserOwned, Base):
    """A heading-delimited section of a file. Retrieval returns these, never whole files."""

    __tablename__ = "knowledge_chunks"
    __table_args__ = (Index("ix_knowledge_chunks_search", "search", postgresql_using="gin"),)

    file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("knowledge_files.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(500))  # "Experience > Example Corp"
    content: Mapped[str] = mapped_column(Text)
    # Headings weigh more than body text. Maintained by Postgres, never written by us.
    search: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(heading, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(content, '')), 'B')",
            persisted=True,
        ),
    )


class Answer(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    """A confirmed answer the user chose to reuse. The current text plus a version count."""

    __tablename__ = "answers"
    __table_args__ = (Index("ix_answers_search", "search", postgresql_using="gin"),)

    question: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(30))
    # Set only for company-specific answers; those are never reused for other companies.
    company: Mapped[str | None] = mapped_column(String(200))
    answer: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    search: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(question, ''))", persisted=True),
    )


class AnswerVersion(UUIDPrimaryKey, UserOwned, Base):
    __tablename__ = "answer_versions"
    __table_args__ = (UniqueConstraint("answer_id", "version"),)

    answer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("answers.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    answer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
