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
    "submitting",
    "submitted",
    "submit_failed",
    "needs_action",
    "manual_only",
]


class SubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: uuid.UUID
    confirm: Literal[True]  # the user pressed "Submit" on a reviewed preview
    target: Literal["practice", "employer"] = "practice"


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
    recruitment_status: str | None = None
    submitted_at: datetime | None = None
    submitted_by: str | None = None
    submission_target: str | None = None
    confirmation_ref: str | None = None
    ats_kind: str | None = None
    status_detail: str | None = None
    action_reason: str | None = None
    application_url: str | None = None


class FormAnswer(BaseModel):
    label: str
    answer: str
    source: str


class ApplicationDetail(ApplicationOut):
    live_preview_ready: bool = False
    form_summary: list[FormAnswer] = []
    events: list[ApplicationEventOut]
