import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.profile.schemas import EducationIn, OptText200, OptUrl, Tag, _opt


class DocumentKind(StrEnum):
    RESUME = "resume"
    TRANSCRIPT = "transcript"
    COVER_LETTER = "cover_letter"
    OTHER = "other"


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: DocumentKind
    label: str | None
    is_default: bool
    filename: str
    content_type: str
    size_bytes: int
    parse_status: str
    parse_error: str | None
    extraction_status: str
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentOut):
    extraction: dict[str, Any] | None
    text_preview: str | None  # first part of the parsed text, for "what did we read?"


class DocumentUpdate(BaseModel):
    label: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None
    is_default: bool | None = None
    kind: DocumentKind | None = None


class ApplyExtraction(BaseModel):
    """Values the user approved (and possibly edited) on the review screen.

    Scalars that are present overwrite the profile field: the user chose them
    explicitly. Skills are merged; education entries are added or fill empty fields.
    """

    full_name: OptText200 = None
    email: _opt(320) = None  # type: ignore[valid-type]
    phone: _opt(50) = None  # type: ignore[valid-type]
    linkedin_url: OptUrl = None
    github_url: OptUrl = None
    website_url: OptUrl = None
    skills: Annotated[list[Tag], Field(default_factory=list, max_length=100)]
    education: Annotated[list[EducationIn], Field(default_factory=list, max_length=20)]
