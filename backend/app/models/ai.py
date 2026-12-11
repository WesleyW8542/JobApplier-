"""Per-user AI provider settings, usage records and provider-switch records."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UserOwned, UUIDPrimaryKey, utcnow


class AIProviderConfig(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "ai_provider_configs"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)

    provider: Mapped[str] = mapped_column(String(30))  # ProviderKind value
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=100)  # lower runs first
    model: Mapped[str | None] = mapped_column(String(100))
    # Encrypted with app.core.crypto (bound to user + purpose). Never returned by the API.
    api_key_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    api_key_key_id: Mapped[str | None] = mapped_column(String(30))
    api_key_hint: Mapped[str | None] = mapped_column(String(8))  # last 4 characters only
    # Limits use what providers reliably report (requests, tokens), not estimated dollars.
    daily_request_limit: Mapped[int | None] = mapped_column(Integer)
    monthly_token_limit: Mapped[int | None] = mapped_column(BigInteger)
    last_status: Mapped[str | None] = mapped_column(String(30))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AISettings(UUIDPrimaryKey, UserOwned, Timestamps, Base):
    __tablename__ = "ai_settings"
    __table_args__ = (UniqueConstraint("user_id"),)

    # Both default to off: no provider switch happens unless the user turned it on.
    allow_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    # Required in addition for a switch from subscription/local billing to a paid API key.
    allow_paid_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    # Share (10-100) of the daily request budget (AI_DAILY_REQUEST_BUDGET) the app may use.
    daily_budget_percent: Mapped[int] = mapped_column(Integer, default=100, server_default="100")


class AIUsageEvent(UUIDPrimaryKey, UserOwned, Base):
    """One provider call. Holds counts and outcomes only: never prompts or outputs."""

    __tablename__ = "ai_usage_events"
    __table_args__ = (Index("ix_ai_usage_events_user_created", "user_id", "created_at"),)

    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(100))
    task: Mapped[str] = mapped_column(String(60))
    billing_mode: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))  # "ok" or an error code
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    reported_cost_usd: Mapped[float | None] = mapped_column(Float)  # only if the provider says
    latency_ms: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProviderSwitchEvent(UUIDPrimaryKey, UserOwned, Base):
    __tablename__ = "provider_switch_events"

    task: Mapped[str] = mapped_column(String(60))
    from_provider: Mapped[str] = mapped_column(String(30))
    to_provider: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
