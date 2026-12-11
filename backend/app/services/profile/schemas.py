"""API shapes for the candidate profile. Input is trimmed and bounded."""

import re
from enum import StrEnum
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

_YM = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _blank_to_none(v: object) -> object:
    """Blank form fields mean "not answered", stored as NULL, never as ''."""
    if isinstance(v, str):
        return v.strip() or None
    return v


Blank = BeforeValidator(_blank_to_none)


def _http_url(v: str | None) -> str | None:
    if v and not re.match(r"^https?://", v, re.I):
        raise ValueError("must start with http:// or https://")
    return v


def _year_month(v: str | None) -> str | None:
    if v and not _YM.match(v):
        raise ValueError("must be YYYY-MM")
    return v


Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
def _opt(max_length: int) -> object:
    """Optional string: blank -> None, otherwise length-bounded."""
    return Annotated[Annotated[str, StringConstraints(max_length=max_length)] | None, Blank]


OptText200 = _opt(200)
OptLongText = _opt(5000)
OptUrl = Annotated[_opt(500), AfterValidator(_http_url)]
OptYearMonth = Annotated[str | None, Blank, AfterValidator(_year_month)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
TagList = Annotated[list[Tag], Field(default_factory=list, max_length=100)]


class WorkAuthorization(StrEnum):
    CITIZEN_OR_PERMANENT_RESIDENT = "citizen_or_permanent_resident"
    VISA_HOLDER = "visa_holder"
    NOT_AUTHORIZED = "not_authorized"


class _Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class EducationIn(_Item):
    school: Text200
    degree: OptText200 = None
    field_of_study: OptText200 = None
    start_date: OptYearMonth = None
    end_date: OptYearMonth = None
    gpa: _opt(20) = None  # type: ignore[valid-type]


class ExperienceIn(_Item):
    company: Text200
    title: Text200
    location: OptText200 = None
    start_date: OptYearMonth = None
    end_date: OptYearMonth = None
    description: OptLongText = None


class ProjectIn(_Item):
    name: Text200
    url: OptUrl = None
    technologies: TagList
    description: OptLongText = None


class ProfileIn(BaseModel):
    """Full replacement of the user's profile (PUT semantics)."""

    full_name: OptText200 = None
    email: _opt(320) = None  # type: ignore[valid-type]
    phone: _opt(50) = None  # type: ignore[valid-type]
    location: OptText200 = None
    linkedin_url: OptUrl = None
    github_url: OptUrl = None
    website_url: OptUrl = None

    # None means "not answered": never inferred, never defaulted.
    work_authorization: Annotated[WorkAuthorization | None, Blank] = None
    requires_sponsorship: bool | None = None

    skills: TagList
    certifications: TagList
    languages: TagList
    preferred_locations: TagList
    employment_types: TagList
    salary_expectation: OptText200 = None
    # USD per hour. None means no minimum.
    min_hourly_pay: Annotated[float | None, Field(ge=0, le=1000)] = None
    availability: OptText200 = None

    education: Annotated[list[EducationIn], Field(default_factory=list, max_length=20)]
    experiences: Annotated[list[ExperienceIn], Field(default_factory=list, max_length=50)]
    projects: Annotated[list[ProjectIn], Field(default_factory=list, max_length=50)]


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)
