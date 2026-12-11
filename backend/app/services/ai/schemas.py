import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.services.ai.base import BillingMode, ProviderKind

ModelName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/\-]*$"
    ),
]


class ProviderConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    enabled: bool
    priority: int
    model: str | None
    has_api_key: bool
    api_key_hint: str | None
    daily_request_limit: int | None
    monthly_token_limit: int | None
    last_status: str | None
    last_checked_at: datetime | None


class ProviderOut(BaseModel):
    kind: ProviderKind
    label: str
    billing_mode: BillingMode
    needs_api_key: bool
    local_only: bool
    available: bool
    default_model: str | None
    model_hint: str
    description: str
    setup: str
    config: ProviderConfigOut | None


class ProviderConfigIn(BaseModel):
    enabled: bool = False
    model: ModelName | None = None
    daily_request_limit: int | None = Field(default=None, ge=1, le=100_000)
    monthly_token_limit: int | None = Field(default=None, ge=1_000, le=10_000_000_000)

    @field_validator("model", mode="before")
    @classmethod
    def _blank(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v


class ApiKeyIn(BaseModel):
    # Write-only. Bounded and whitespace-free; the provider validates it for real.
    api_key: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=10, max_length=500, pattern=r"^\S+$"),
    ]


class OrderIn(BaseModel):
    order: list[ProviderKind] = Field(min_length=1, max_length=10)


class AISettingsIO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    allow_fallback: bool
    allow_paid_fallback: bool
    # None keeps the current value (the advanced form doesn't send it).
    daily_budget_percent: int | None = Field(default=None, ge=10, le=100)


class AISettingsOut(AISettingsIO):
    daily_budget_percent: int
    daily_request_cap: int  # requests per day this percentage allows
    requests_today: int  # AI requests made today (UTC), all providers


class CheckOut(BaseModel):
    status: str
    detail: str | None = None
    models: list[str] = Field(default_factory=list)


class TestRunOut(BaseModel):
    provider: ProviderKind
    model: str | None
    output: dict[str, Any]
    latency_ms: float
    attempts: list[dict[str, str]]


class ProviderUsageOut(BaseModel):
    provider: str
    requests_today: int
    errors_today: int
    requests_month: int
    input_tokens_month: int | None
    output_tokens_month: int | None


class UsageEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: str
    model: str | None
    task: str
    billing_mode: str
    status: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float | None
    created_at: datetime


class SwitchEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task: str
    from_provider: str
    to_provider: str
    reason: str
    created_at: datetime


class UsageOut(BaseModel):
    providers: list[ProviderUsageOut]
    recent: list[UsageEventOut]
    switches: list[SwitchEventOut]
