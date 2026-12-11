import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

ApplicationStatus = Literal[
    "draft",
    "awaiting_answers",
    "ready_to_resume",
    "needs_review",
    "preview_ready",
    "preview_failed",
]


class DryRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: uuid.UUID


class ApplicationEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: ApplicationStatus
    created_at: datetime


class ApplicationOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    title: str
    company: str
    status: ApplicationStatus
    missing_fields: list[str]
    resume_attached: bool
    updated_at: datetime


class ApplicationDetail(ApplicationOut):
    events: list[ApplicationEventOut]
