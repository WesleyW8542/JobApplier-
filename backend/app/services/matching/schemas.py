import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


class MatchState(StrEnum):
    new = "new"
    saved = "saved"
    dismissed = "dismissed"


class StateIn(BaseModel):
    state: MatchState


class MatchSummary(BaseModel):
    score: int
    rules_score: int
    ai_score: int | None
    eligibility_status: str
    state: str
    ai_stale: bool
    # Fit for the user's interests, 0–100, and its band: relevant | review | not_relevant.
    relevance_score: int | None = None
    relevance: str | None = None


class EligibilityCheck(BaseModel):
    check: str
    result: str  # pass | review | fail
    detail: str
    excerpt: str | None = None  # the posting's own words behind the check


class MatchDetail(MatchSummary):
    job_id: uuid.UUID
    eligibility: list[EligibilityCheck]
    rules_detail: dict[str, Any]
    ai_explanation: dict[str, Any] | None
    ai_provider: str | None
    ai_model: str | None
    ai_scored_at: datetime | None
    relevance_reason: str | None = None
    relevance_by: str | None = None  # rules | ai
    description_status: str | None = None  # fetched | unavailable | closed | retry


class RefreshResult(BaseModel):
    updated: int
    total: int
