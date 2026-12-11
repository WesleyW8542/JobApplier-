import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

Category = Literal[
    "application_received",
    "assessment",
    "interview",
    "offer",
    "rejection",
    "action_required",
]


class MailboxOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    mailbox: str
    status: str
    tracking_enabled: bool
    last_synced_at: datetime | None
    last_sync_error: str | None


class RecruitmentStatus(BaseModel):
    mailboxes: list[MailboxOut]
    unreviewed: int


class TrackingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class Deadline(BaseModel):
    date: date
    context: str


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sender: str
    sender_domain: str
    subject: str
    snippet: str
    received_at: datetime
    category: Category
    confidence: float
    company: str | None
    application_id: uuid.UUID | None
    deadlines: list[Deadline]
    suspicious: bool
    flags: list[str]
    web_link: str | None
    status_applied: str | None
    reviewed: bool


class MessageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category | None = None
    application_id: uuid.UUID | None = None
    reviewed: bool | None = None


class DeadlineOut(BaseModel):
    message_id: uuid.UUID
    company: str | None
    category: Category
    date: date
    context: str
    application_id: uuid.UUID | None


class SyncOut(BaseModel):
    fetched: int
    stored: int
    linked: int
    status_updates: int
    suspicious: int
    errors: list[str]
