import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AutomationSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    discovery_interval_hours: int = Field(default=6, ge=1, le=48)
    auto_ai_score: bool = False
    ai_daily_limit: int = Field(default=10, ge=0, le=100)
    prepare_drafts: bool = False
    drafts_daily_limit: int = Field(default=5, ge=0, le=25)


class AutomationSettingsOut(AutomationSettingsIn):
    model_config = ConfigDict(from_attributes=True)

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
    operating_mode: str
    task_counts: dict[str, int]


class RunNowOut(BaseModel):
    queued: bool
    message: str
