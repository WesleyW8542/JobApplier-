"""Per-user match results for shared jobs: eligibility checks, scores and explanations."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


class JobMatch(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "job_matches"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id"),
        Index("ix_job_matches_user_score", "user_id", "score"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    # eligible | needs_review | ineligible
    eligibility_status: Mapped[str] = mapped_column(String(20))
    eligibility: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    rules_score: Mapped[int] = mapped_column(Integer)
    rules_detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    inputs_hash: Mapped[str] = mapped_column(String(64))  # profile + preferences + job
    ai_score: Mapped[int | None] = mapped_column(Integer)
    ai_explanation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ai_provider: Mapped[str | None] = mapped_column(String(30))
    ai_model: Mapped[str | None] = mapped_column(String(100))
    ai_inputs_hash: Mapped[str | None] = mapped_column(String(64))
    ai_scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # For roles outside the user's title keywords: would this internship help a software
    # résumé? relevant | not_relevant, judged by AI (or rules when no AI is available).
    relevance: Mapped[str | None] = mapped_column(String(16))
    relevance_reason: Mapped[str | None] = mapped_column(String(300))
    # 0–100 fit for the user's interests (M19), from rules and, for borderline roles, AI.
    # relevance holds its band: relevant (apply) | review | not_relevant (skip).
    relevance_score: Mapped[int | None] = mapped_column(Integer)
    relevance_by: Mapped[str | None] = mapped_column(String(8))  # rules | ai
    relevance_inputs: Mapped[str | None] = mapped_column(String(64))  # match inputs scored
    score: Mapped[int] = mapped_column(Integer)  # what the UI shows: blended when AI scored
    state: Mapped[str] = mapped_column(String(20), default="new")  # new | saved | dismissed
