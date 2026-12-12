import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.logging import redact


class AutomationSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    # At least 10 minutes: a source is never re-downloaded sooner (discovery COOLDOWN).
    discovery_interval_minutes: int = Field(default=360, ge=10, le=2880)
    auto_ai_score: bool = False
    ai_daily_limit: int = Field(default=10, ge=0, le=100)
    prepare_drafts: bool = False
    drafts_daily_limit: int = Field(default=5, ge=0, le=25)
    submissions_daily_limit: int = Field(default=3, ge=0, le=10)


Instruction = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=240, pattern=r"^[^\r\n]+$"),
]


class ApplicationInstructionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_instructions: list[Instruction] = Field(default_factory=list, max_length=10)

    @field_validator("application_instructions")
    @classmethod
    def no_secrets(cls, instructions: list[str]) -> list[str]:
        if any(redact(line) != line for line in instructions):
            raise ValueError("Remove credentials from your application instructions.")
        return instructions


class ModeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["dry_run", "review", "autonomous"]
    # Autonomous submits without asking each time, so it needs an explicit acknowledgement.
    acknowledge_autonomous: bool = False


class AutomationSettingsOut(AutomationSettingsIn, ApplicationInstructionsIn):
    model_config = ConfigDict(from_attributes=True)

    operating_mode: str
    mode_changed_at: datetime | None
    paused: bool
    paused_at: datetime | None
    next_discovery_at: datetime | None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    state: str
    attempts: int
    max_attempts: int
    scheduled_for: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any] | None
    last_error: str | None
    created_at: datetime


class AutomationStatus(BaseModel):
    settings: AutomationSettingsOut
    worker_online: bool
    worker_last_seen: datetime | None
    globally_paused: bool
    employer_submission: bool = False
    operating_mode: str  # effective: the user's choice, capped by the server
    max_operating_mode: str
    submissions_today: int
    review_application_id: uuid.UUID | None = None
    task_counts: dict[str, int]


class RunNowOut(BaseModel):
    queued: bool
    message: str
