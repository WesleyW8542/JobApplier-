import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NotificationSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    daily_report: bool = False
    report_interval_hours: int | None = Field(default=None, ge=2, le=12)
    report_hour: int = Field(default=8, ge=0, le=23)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    email_delivery: bool = False
    urgent_alerts: bool = True

    @field_validator("timezone")
    @classmethod
    def known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone. Use a name like America/New_York.") from exc
        return value


class NotificationSettingsOut(NotificationSettingsIn):
    model_config = ConfigDict(from_attributes=True)

    next_report_at: datetime | None


class ReportSettingsStatus(BaseModel):
    settings: NotificationSettingsOut
    email_configured: bool  # SMTP is set up on the server
    recipient: str  # always the account's own address
    unread: int


class ReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    subject: str
    period_start: datetime
    period_end: datetime
    delivery: str
    sent_at: datetime | None
    delivery_error: str | None
    read_at: datetime | None
    created_at: datetime


class ReportDetail(ReportSummary):
    body_text: str
    content: dict[str, Any]


class ReportPreview(BaseModel):
    subject: str
    body_text: str
    content: dict[str, Any]
