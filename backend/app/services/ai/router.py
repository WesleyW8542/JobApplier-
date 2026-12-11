"""Chooses a provider for each request and enforces the fallback and limit rules.

Order of operations for one request:
0. Nothing runs once the user's daily budget (usage slider) is used up for the day.
1. Candidates = the user's enabled, available, fully configured providers by priority.
2. Each candidate is skipped if its daily request or monthly token limit is used up.
3. The first candidate is always tried. Moving to another one needs ``allow_fallback``;
   moving from subscription or local billing to a paid API key also needs
   ``allow_paid_fallback``. Refusals never trigger a fallback: a decline is respected,
   not shopped around.
4. Invalid output and timeouts get one retry on the same provider.
5. Every attempt is recorded (counts only); every switch is recorded with its reason.
6. Output is validated against the request's JSON Schema before it is returned.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto import SecretBox
from app.models.ai import AIProviderConfig, AIUsageEvent, ProviderSwitchEvent
from app.services.ai import service as ai_service
from app.services.ai.base import (
    AIProvider,
    AIRequest,
    AIResult,
    BillingMode,
    ProviderAuthError,
    ProviderError,
    ProviderKind,
    ProviderNotInstalledError,
    ProviderOutputError,
    ProviderRateLimitedError,
    ProviderRefusedError,
    ProviderRequestError,
    ProviderStatus,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ProviderUsageExhaustedError,
)
from app.services.ai.registry import CATALOG, build_provider

logger = logging.getLogger(__name__)

ProviderFactory = Callable[[ProviderKind, AIProviderConfig, str | None], AIProvider]


class NoProviderConfiguredError(Exception):
    """Message is safe to show to the user."""


@dataclass
class Attempt:
    provider: ProviderKind
    outcome: str  # "ok" or a reason code


@dataclass
class AIUnavailableError(Exception):
    """No provider could complete the request. Callers pause the work and tell the user."""

    attempts: list[Attempt] = field(default_factory=list)
    message: str = "No AI provider could complete this request."

    def __str__(self) -> str:
        return self.message


@dataclass
class RoutedResult:
    result: AIResult
    attempts: list[Attempt]


def reason_code(exc: ProviderError) -> str:
    return {
        ProviderRateLimitedError: "rate_limited",
        ProviderUsageExhaustedError: "usage_exhausted",
        ProviderAuthError: "auth_required",
        ProviderTimeoutError: "timeout",
        ProviderUnavailableError: "unavailable",
        ProviderOutputError: "invalid_output",
        ProviderRefusedError: "refused",
        ProviderRequestError: "request_rejected",
        ProviderNotInstalledError: "not_installed",
    }.get(type(exc), "error")


STATUS_FOR_REASON = {
    "auth_required": ProviderStatus.AUTH_REQUIRED,
    "rate_limited": ProviderStatus.RATE_LIMITED,
    "usage_exhausted": ProviderStatus.USAGE_EXHAUSTED,
    "not_installed": ProviderStatus.NOT_INSTALLED,
    "unavailable": ProviderStatus.CONNECTION_FAILED,
}


def validate_output(schema: dict, output: dict) -> None:
    try:
        validator = Draft202012Validator(schema)
    except SchemaError as exc:  # our own bug, not the provider's
        raise ValueError("Invalid output schema.") from exc
    error = next(iter(validator.iter_errors(output)), None)
    if error is not None:
        raise ProviderOutputError("The response didn't match the expected format.")


def _start_of_day() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def _start_of_month() -> datetime:
    return _start_of_day().replace(day=1)


class AIRouter:
    def __init__(
        self, settings: Settings, box: SecretBox, factory: ProviderFactory | None = None
    ) -> None:
        self.settings = settings
        self.box = box
        self._factory = factory or self._default_factory

    def _default_factory(
        self, kind: ProviderKind, config: AIProviderConfig, api_key: str | None
    ) -> AIProvider:
        return build_provider(kind, model=config.model, api_key=api_key, settings=self.settings)

    def make_provider(self, config: AIProviderConfig) -> AIProvider:
        kind = ProviderKind(config.provider)
        return self._factory(kind, config, ai_service.decrypt_api_key(self.box, config))

    # --- limits ---------------------------------------------------------------------

    @staticmethod
    def limit_reason(db: Session, config: AIProviderConfig) -> str | None:
        base = (
            select(func.count())
            .select_from(AIUsageEvent)
            .where(AIUsageEvent.user_id == config.user_id, AIUsageEvent.provider == config.provider)
        )
        if config.daily_request_limit is not None:
            used = db.scalar(base.where(AIUsageEvent.created_at >= _start_of_day())) or 0
            if used >= config.daily_request_limit:
                return "daily_limit"
        if config.monthly_token_limit is not None:
            tokens = (
                db.scalar(
                    select(
                        func.coalesce(
                            func.sum(
                                func.coalesce(AIUsageEvent.input_tokens, 0)
                                + func.coalesce(AIUsageEvent.output_tokens, 0)
                            ),
                            0,
                        )
                    ).where(
                        AIUsageEvent.user_id == config.user_id,
                        AIUsageEvent.provider == config.provider,
                        AIUsageEvent.created_at >= _start_of_month(),
                    )
                )
                or 0
            )
            if tokens >= config.monthly_token_limit:
                return "monthly_token_limit"
        return None

    # --- the request ----------------------------------------------------------------

    async def run(self, db: Session, user_id: uuid.UUID, request: AIRequest) -> RoutedResult:
        candidates = ai_service.usable_configs(db, user_id, self.settings)
        if not candidates:
            raise NoProviderConfiguredError(
                "No AI provider is set up. Enable one on the AI Providers page."
            )
        prefs = ai_service.get_settings(db, user_id)
        cap = ai_service.daily_cap(self.settings, prefs)
        if ai_service.requests_today(db, user_id) >= cap:
            # The user's usage slider: stop for the day before any provider is called.
            raise AIUnavailableError(
                [Attempt(ProviderKind(candidates[0].provider), "daily_budget")],
                f"Today's AI budget ({cap} requests) is used up. It resets at midnight UTC, "
                "or raise it on the AI Providers page.",
            )
        primary_billing = CATALOG[ProviderKind(candidates[0].provider)].billing_mode
        attempts: list[Attempt] = []

        for index, config in enumerate(candidates):
            kind = ProviderKind(config.provider)
            info = CATALOG[kind]
            if index > 0:
                if not prefs.allow_fallback:
                    break
                paid_switch = (
                    info.billing_mode is BillingMode.API_KEY
                    and primary_billing is not BillingMode.API_KEY
                )
                if paid_switch and not prefs.allow_paid_fallback:
                    attempts.append(Attempt(kind, "paid_fallback_not_allowed"))
                    continue
            limited = self.limit_reason(db, config)
            if limited:
                attempts.append(Attempt(kind, limited))
                continue

            provider = self.make_provider(config)
            outcome, result = await self._try(db, user_id, config, provider, request)
            attempts.append(Attempt(kind, outcome))
            if result is not None:
                if index > 0:
                    db.add(
                        ProviderSwitchEvent(
                            user_id=user_id,
                            task=request.task,
                            from_provider=candidates[0].provider,
                            to_provider=config.provider,
                            reason=attempts[0].outcome,
                        )
                    )
                    db.commit()
                    logger.info(
                        "ai provider switch user_id=%s task=%s %s -> %s reason=%s",
                        user_id,
                        request.task,
                        candidates[0].provider,
                        config.provider,
                        attempts[0].outcome,
                    )
                return RoutedResult(result, attempts)
            if outcome == "refused":
                break

        raise AIUnavailableError(attempts)

    async def _try(
        self,
        db: Session,
        user_id: uuid.UUID,
        config: AIProviderConfig,
        provider: AIProvider,
        request: AIRequest,
    ) -> tuple[str, AIResult | None]:
        info = CATALOG[ProviderKind(config.provider)]
        for attempt in range(2):
            try:
                result = await provider.run_structured(request)
                validate_output(request.output_schema, result.output)
            except ProviderError as exc:
                code = reason_code(exc)
                self._record(db, user_id, config, info.billing_mode, request, code, None)
                if code in STATUS_FOR_REASON:
                    config.last_status = STATUS_FOR_REASON[code].value
                    db.commit()
                if exc.retryable and code in ("invalid_output", "timeout") and attempt == 0:
                    continue
                return code, None
            self._record(db, user_id, config, info.billing_mode, request, "ok", result)
            return "ok", result
        return "error", None  # unreachable; keeps type checkers happy

    @staticmethod
    def _record(
        db: Session,
        user_id: uuid.UUID,
        config: AIProviderConfig,
        billing: BillingMode,
        request: AIRequest,
        status: str,
        result: AIResult | None,
    ) -> None:
        db.add(
            AIUsageEvent(
                user_id=user_id,
                provider=config.provider,
                task=request.task,
                billing_mode=billing.value,
                status=status,
                model=(result.model if result else None) or config.model,
                input_tokens=result.usage.input_tokens if result else None,
                output_tokens=result.usage.output_tokens if result else None,
                reported_cost_usd=result.usage.estimated_cost_usd if result else None,
                latency_ms=result.latency_ms if result else None,
            )
        )
        db.commit()
