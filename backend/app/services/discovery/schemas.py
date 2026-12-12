import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.discovery.base import EmploymentType
from app.services.matching.schemas import MatchSummary


class SourceKind(StrEnum):
    greenhouse = "greenhouse"
    lever = "lever"
    ashby = "ashby"
    simplify = "simplify"
    jobright = "jobright"
    radar = "radar"


Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class SourceIn(BaseModel):
    kind: SourceKind
    # A board URL or just its name. Parsed and validated server-side.
    identifier: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


class SourceUpdate(BaseModel):
    enabled: bool


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    identifier: str
    label: str | None
    enabled: bool
    last_fetched_at: datetime | None
    last_status: str | None
    last_error: str | None
    job_count: int
    created_at: datetime


class FetchResult(BaseModel):
    source: SourceOut
    fetched: bool  # False when recent results were reused (cooldown)
    message: str
    new_jobs: int = 0
    closed_jobs: int = 0


class PreferencesIO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    keywords: list[Term] = Field(default_factory=list, max_length=50)
    exclude_keywords: list[Term] = Field(default_factory=list, max_length=50)
    locations: list[Term] = Field(default_factory=list, max_length=50)
    remote_ok: bool = True
    employment_types: list[EmploymentType] = Field(default_factory=list)
    max_age_days: int = Field(default=30, ge=1, le=365)
    min_score: int = Field(default=60, ge=0, le=100)
    countries: list[Term] = Field(default_factory=list, max_length=20)
    target_seasons: list[Term] = Field(default_factory=list, max_length=8)
    interests: list[Term] = Field(default_factory=list, max_length=30)
    internships_only: bool = False
    max_experience_years: int = Field(default=1, ge=0, le=20)
    apply_min_score: int = Field(default=75, ge=0, le=100)
    review_min_score: int = Field(default=55, ge=0, le=100)
    apply_within_days: int = Field(default=14, ge=1, le=120)


class JobRefOut(BaseModel):
    source: str
    board: str
    url: str
    active: bool


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: str
    title: str
    location: str | None
    remote: bool | None
    employment_type: str | None
    application_url: str
    posted_at: datetime | None
    posted_date_confidence: str
    deadline: datetime | None
    salary_text: str | None
    status: str
    first_seen_at: datetime
    closed_at: datetime | None
    match: MatchSummary | None = None


class JobDetail(JobOut):
    description: str
    sources: list[JobRefOut]


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
