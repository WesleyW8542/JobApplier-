import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AutomationSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    discovery_interval_hours: int = Field(default=6, ge=1, le=48)
    auto_ai_score: bool = False
    ai_daily_limit: int = Field(default=10, ge=0, le=100)
    prepare_drafts: bool = False
    drafts_daily_limit: int = Field(default=5, ge=0, le=25)
    submissions_daily_limit: int = Field(default=3, ge=0, le=10)


class ModeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["dry_run", "review", "autonomous"]
    # Autonomous submits without asking each time, so it needs an explicit acknowledgement.
    acknowledge_autonomous: bool = False


class AutomationSettingsOut(AutomationSettingsIn):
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
    operating_mode: str  # effective: the user's choice, capped by the server
    max_operating_mode: str
    submissions_today: int
    task_counts: dict[str, int]


class RunNowOut(BaseModel):
    queued: bool
    message: str
