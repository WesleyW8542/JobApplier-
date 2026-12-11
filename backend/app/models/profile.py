"""Candidate profile: the confirmed source of truth for applications.

Sensitive answers (work authorization, sponsorship) are nullable and stay NULL
until the user sets them explicitly. The app never infers them.
"""

from decimal import Decimal

from sqlalchemy import Boolean, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey


def _str_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(String(200)), default=list, server_default="{}")


class CandidateProfile(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "candidate_profiles"
    __table_args__ = (UniqueConstraint("user_id"),)  # exactly one profile per user

    full_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    location: Mapped[str | None] = mapped_column(String(200))
    linkedin_url: Mapped[str | None] = mapped_column(String(500))
    github_url: Mapped[str | None] = mapped_column(String(500))
    website_url: Mapped[str | None] = mapped_column(String(500))

    work_authorization: Mapped[str | None] = mapped_column(String(50))
    requires_sponsorship: Mapped[bool | None] = mapped_column(Boolean)

    skills: Mapped[list[str]] = _str_array()
    certifications: Mapped[list[str]] = _str_array()
    languages: Mapped[list[str]] = _str_array()
    preferred_locations: Mapped[list[str]] = _str_array()
    employment_types: Mapped[list[str]] = _str_array()
    salary_expectation: Mapped[str | None] = mapped_column(String(200))
    # Lowest acceptable pay in USD per hour. Jobs posting less are skipped (M17+).
    min_hourly_pay: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    availability: Mapped[str | None] = mapped_column(String(200))


class _ProfileItem(UUIDPrimaryKey, UserOwned, Timestamps):
    position: Mapped[int] = mapped_column(Integer, default=0)  # display order


class Education(_ProfileItem, Base):
    __tablename__ = "education"

    school: Mapped[str] = mapped_column(String(200))
    degree: Mapped[str | None] = mapped_column(String(200))
    field_of_study: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[str | None] = mapped_column(String(7))  # YYYY-MM
    end_date: Mapped[str | None] = mapped_column(String(7))  # expected graduation if future
    gpa: Mapped[str | None] = mapped_column(String(20))  # as the user states it, e.g. "3.8/4.0"


class Experience(_ProfileItem, Base):
    __tablename__ = "experiences"

    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[str | None] = mapped_column(String(7))
    end_date: Mapped[str | None] = mapped_column(String(7))  # NULL = current
    description: Mapped[str | None] = mapped_column(Text)


class Project(_ProfileItem, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(500))
    technologies: Mapped[list[str]] = _str_array()
    description: Mapped[str | None] = mapped_column(Text)
