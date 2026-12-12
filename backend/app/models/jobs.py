"""Job postings (shared, public data), where they came from, and per-user sources/preferences."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey, utcnow


class Job(UUIDPrimaryKey, Base):
    """One posting, deduplicated across sources by fingerprint. Public data: no user_id."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_posted", "status", "posted_at"),)

    fingerprint: Mapped[str] = mapped_column(String(32), unique=True)
    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    location: Mapped[str | None] = mapped_column(String(500))
    remote: Mapped[bool | None] = mapped_column(Boolean)
    employment_type: Mapped[str | None] = mapped_column(String(30))
    internship_track: Mapped[str | None] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(Text, default="")  # plain text, never HTML
    # Full posting fetched from the employer's job system (M19):
    # None (not tried) | fetched | unavailable | closed
    description_status: Mapped[str | None] = mapped_column(String(12))
    description_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    application_url: Mapped[str] = mapped_column(String(2000))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    posted_date_confidence: Mapped[str] = mapped_column(String(10), default="unknown")
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    salary_text: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | closed
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobSourceRef(UUIDPrimaryKey, Base):
    """Where a job was seen. A job closes when none of its refs is still active."""

    __tablename__ = "job_source_refs"
    __table_args__ = (
        UniqueConstraint("source", "board", "source_job_id"),
        Index("ix_job_source_refs_source_board", "source", "board"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    # greenhouse | lever | ashby | simplify | jobright
    source: Mapped[str] = mapped_column(String(20))
    board: Mapped[str] = mapped_column(String(200))  # board token / company slug / list name
    source_job_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2000))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobSource(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    """A board the user follows. Jobs are visible to a user only through their sources."""

    __tablename__ = "job_sources"
    __table_args__ = (UniqueConstraint("user_id", "kind", "identifier"),)

    kind: Mapped[str] = mapped_column(String(20))
    identifier: Mapped[str] = mapped_column(String(200))
    label: Mapped[str | None] = mapped_column(String(200))  # company name from the board
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))  # ok | error
    last_error: Mapped[str | None] = mapped_column(String(300))
    job_count: Mapped[int] = mapped_column(Integer, default=0)


def _str_array():
    return mapped_column(ARRAY(String(200)), default=list, server_default="{}")


class JobPreferences(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    """Targeting filters and the recommendation threshold."""

    __tablename__ = "job_preferences"
    __table_args__ = (UniqueConstraint("user_id"),)

    keywords: Mapped[list[str]] = _str_array()  # any of these in the title
    exclude_keywords: Mapped[list[str]] = _str_array()  # none of these in the title
    locations: Mapped[list[str]] = _str_array()  # any of these in the location
    remote_ok: Mapped[bool] = mapped_column(Boolean, default=True)  # remote jobs always match
    employment_types: Mapped[list[str]] = _str_array()  # internship | full_time | ...
    max_age_days: Mapped[int] = mapped_column(Integer, default=30)
    # Match score at or above which a job counts as recommended (M7).
    min_score: Mapped[int] = mapped_column(Integer, default=60, server_default="60")
    # Screening (M19). Empty lists mean no limit.
    countries: Mapped[list[str]] = _str_array()  # e.g. United States
    target_seasons: Mapped[list[str]] = _str_array()  # e.g. Summer 2027
    interests: Mapped[list[str]] = _str_array()  # e.g. backend engineering, applied AI
    internships_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    max_experience_years: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Relevance bands: apply automatically at or above, review queue at or above, else skip.
    apply_min_score: Mapped[int] = mapped_column(Integer, default=75, server_default="75")
    review_min_score: Mapped[int] = mapped_column(Integer, default=55, server_default="55")
    # Only postings this recent are applied to (closed ones never are).
    apply_within_days: Mapped[int] = mapped_column(Integer, default=14, server_default="14")
