"""Per-user AI provider settings. Every function is scoped by ``user_id``."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto import DecryptionError, SecretBox
from app.models.ai import AIProviderConfig, AISettings, AIUsageEvent, ProviderSwitchEvent
from app.services.ai.base import ProviderKind
from app.services.ai.registry import CATALOG, is_available

logger = logging.getLogger(__name__)


class AIConfigError(Exception):
    """Message is safe to show to the user."""


def _purpose(provider: str) -> str:
    return f"ai_api_key:{provider}"


# --- settings -----------------------------------------------------------------------


def daily_cap(settings: Settings, prefs: AISettings) -> int:
    """Requests per day the user's usage slider allows (at least one)."""
    return max(1, settings.ai_daily_request_budget * prefs.daily_budget_percent // 100)


def requests_today(db: Session, user_id: uuid.UUID) -> int:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.scalar(
            select(func.count())
            .select_from(AIUsageEvent)
            .where(AIUsageEvent.user_id == user_id, AIUsageEvent.created_at >= start)
        )
        or 0
    )


def get_settings(db: Session, user_id: uuid.UUID) -> AISettings:
    query = select(AISettings).where(AISettings.user_id == user_id)
    prefs = db.scalar(query)
    if prefs is None:
        # Two first requests can race (the page loads settings twice): insert-or-skip.
        db.execute(
            insert(AISettings)
            .values(
                id=uuid.uuid4(), user_id=user_id, allow_fallback=False, allow_paid_fallback=False
            )
            .on_conflict_do_nothing(index_elements=[AISettings.user_id])
        )
        prefs = db.scalar(query)
    return prefs


def update_settings(
    db: Session,
    user_id: uuid.UUID,
    *,
    allow_fallback: bool,
    allow_paid_fallback: bool,
    daily_budget_percent: int | None = None,
) -> AISettings:
    prefs = get_settings(db, user_id)
    prefs.allow_fallback = allow_fallback
    if daily_budget_percent is not None:
        prefs.daily_budget_percent = daily_budget_percent
    # Paid fallback only means something when fallback is on.
    prefs.allow_paid_fallback = allow_paid_fallback and allow_fallback
    db.commit()
    logger.info(
        "ai settings user_id=%s fallback=%s paid_fallback=%s",
        user_id,
        prefs.allow_fallback,
        prefs.allow_paid_fallback,
    )
    return prefs


# --- provider configs ---------------------------------------------------------------


def list_configs(db: Session, user_id: uuid.UUID) -> list[AIProviderConfig]:
    return list(
        db.scalars(
            select(AIProviderConfig)
            .where(AIProviderConfig.user_id == user_id)
            .order_by(AIProviderConfig.priority, AIProviderConfig.provider)
        )
    )


def get_config(db: Session, user_id: uuid.UUID, kind: ProviderKind) -> AIProviderConfig | None:
    return db.scalar(
        select(AIProviderConfig).where(
            AIProviderConfig.user_id == user_id, AIProviderConfig.provider == kind.value
        )
    )


def get_or_create_config(db: Session, user_id: uuid.UUID, kind: ProviderKind) -> AIProviderConfig:
    config = get_config(db, user_id, kind)
    if config is None:
        top = db.scalar(
            select(func.max(AIProviderConfig.priority)).where(AIProviderConfig.user_id == user_id)
        )
        db.execute(
            insert(AIProviderConfig)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                provider=kind.value,
                enabled=False,
                priority=(top or 0) + 10,
            )
            .on_conflict_do_nothing(
                index_elements=[AIProviderConfig.user_id, AIProviderConfig.provider]
            )
        )
        config = get_config(db, user_id, kind)
    return config


def update_config(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    kind: ProviderKind,
    *,
    enabled: bool,
    model: str | None,
    daily_request_limit: int | None,
    monthly_token_limit: int | None,
) -> AIProviderConfig:
    info = CATALOG[kind]
    if enabled and not is_available(info, settings):
        raise AIConfigError(f"{info.label} is only available when running on your own computer.")
    config = get_or_create_config(db, user_id, kind)
    if enabled and info.needs_api_key and config.api_key_ciphertext is None:
        raise AIConfigError(f"Add an API key for {info.label} before enabling it.")
    config.enabled = enabled
    config.model = model
    config.daily_request_limit = daily_request_limit
    config.monthly_token_limit = monthly_token_limit
    db.commit()
    return config


def set_order(db: Session, user_id: uuid.UUID, order: list[ProviderKind]) -> None:
    if len(set(order)) != len(order):
        raise AIConfigError("Each provider can appear only once.")
    for position, kind in enumerate(order):
        get_or_create_config(db, user_id, kind).priority = (position + 1) * 10
    db.commit()


def set_api_key(
    db: Session, box: SecretBox, user_id: uuid.UUID, kind: ProviderKind, api_key: str
) -> AIProviderConfig:
    if not CATALOG[kind].needs_api_key:
        raise AIConfigError(f"{CATALOG[kind].label} doesn't use an API key.")
    config = get_or_create_config(db, user_id, kind)
    config.api_key_ciphertext = box.encrypt(api_key, user_id=user_id, purpose=_purpose(kind.value))
    config.api_key_key_id = box.key_id
    config.api_key_hint = api_key[-4:]
    config.last_status = None
    db.commit()
    logger.info("ai api key saved user_id=%s provider=%s", user_id, kind.value)  # never the key
    return config


def clear_api_key(db: Session, user_id: uuid.UUID, kind: ProviderKind) -> None:
    config = get_config(db, user_id, kind)
    if config is None:
        return
    config.api_key_ciphertext = None
    config.api_key_key_id = None
    config.api_key_hint = None
    if CATALOG[kind].needs_api_key:
        config.enabled = False
    db.commit()
    logger.info("ai api key removed user_id=%s provider=%s", user_id, kind.value)


def decrypt_api_key(box: SecretBox, config: AIProviderConfig) -> str | None:
    if config.api_key_ciphertext is None:
        return None
    try:
        return box.decrypt(
            config.api_key_ciphertext, user_id=config.user_id, purpose=_purpose(config.provider)
        )
    except DecryptionError:
        logger.error(
            "ai api key could not be decrypted user_id=%s provider=%s",
            config.user_id,
            config.provider,
        )
        return None


def usable_configs(db: Session, user_id: uuid.UUID, settings: Settings) -> list[AIProviderConfig]:
    out = []
    for config in list_configs(db, user_id):
        if not config.enabled:
            continue
        try:
            info = CATALOG[ProviderKind(config.provider)]
        except ValueError:
            continue
        if not is_available(info, settings):
            continue
        if info.needs_api_key and config.api_key_ciphertext is None:
            continue
        out.append(config)
    return out


def mark_checked(db: Session, config: AIProviderConfig, status: str) -> None:
    config.last_status = status
    config.last_checked_at = datetime.now(UTC)
    db.commit()


# --- usage --------------------------------------------------------------------------


def usage_summary(db: Session, user_id: uuid.UUID) -> dict:
    now = datetime.now(UTC)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    rows = db.execute(
        select(
            AIUsageEvent.provider,
            func.count().filter(AIUsageEvent.created_at >= day),
            func.count().filter(AIUsageEvent.status != "ok", AIUsageEvent.created_at >= day),
            func.count(),
            func.sum(AIUsageEvent.input_tokens),
            func.sum(AIUsageEvent.output_tokens),
        )
        .where(AIUsageEvent.user_id == user_id, AIUsageEvent.created_at >= month)
        .group_by(AIUsageEvent.provider)
    ).all()
    recent = db.scalars(
        select(AIUsageEvent)
        .where(AIUsageEvent.user_id == user_id, AIUsageEvent.created_at >= now - timedelta(days=30))
        .order_by(AIUsageEvent.created_at.desc())
        .limit(50)
    ).all()
    switches = db.scalars(
        select(ProviderSwitchEvent)
        .where(ProviderSwitchEvent.user_id == user_id)
        .order_by(ProviderSwitchEvent.created_at.desc())
        .limit(20)
    ).all()
    return {
        "providers": [
            {
                "provider": p,
                "requests_today": today,
                "errors_today": errors,
                "requests_month": month_n,
                "input_tokens_month": tin,
                "output_tokens_month": tout,
            }
            for p, today, errors, month_n, tin, tout in rows
        ],
        "recent": recent,
        "switches": switches,
    }
