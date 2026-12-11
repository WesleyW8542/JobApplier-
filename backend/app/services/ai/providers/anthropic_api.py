"""Anthropic Messages API with the user's own API key (official ``anthropic`` SDK)."""

import json
import time
from datetime import UTC, datetime

import anthropic

from app.services.ai.base import (
    AIProvider,
    AIRequest,
    AIResult,
    BillingMode,
    ProviderAuthError,
    ProviderError,
    ProviderKind,
    ProviderOutputError,
    ProviderRateLimitedError,
    ProviderRefusedError,
    ProviderRequestError,
    ProviderStatus,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ProviderUsageExhaustedError,
    TokenUsage,
    UsageStatus,
)
from app.services.ai.prompting import system_prompt, user_prompt

DEFAULT_MODEL = "claude-opus-5-5"
# Models that accept server-side refusal fallbacks (re-run on a fallback model inside the
# same call, billed to the same key). Other models are called without the parameter.
_FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    value = exc.response.headers.get("retry-after") if exc.response is not None else None
    try:
        return float(value) if value else None
    except ValueError:
        return None


def map_error(exc: Exception) -> ProviderError:
    """SDK exceptions -> our typed errors. Messages are ours: provider text may echo input."""
    if isinstance(exc, anthropic.APITimeoutError):
        return ProviderTimeoutError("Anthropic request timed out.")
    if isinstance(exc, anthropic.APIConnectionError):
        return ProviderUnavailableError("Couldn't reach the Anthropic API.")
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ProviderAuthError("Anthropic rejected the API key.")
    if isinstance(exc, anthropic.RateLimitError):
        return ProviderRateLimitedError("Anthropic rate limit reached.", _retry_after(exc))
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code == 402:
            return ProviderUsageExhaustedError("Anthropic account billing problem.")
        if exc.status_code in (400, 404, 413, 422):
            return ProviderRequestError(f"Anthropic rejected the request ({exc.status_code}).")
        return ProviderUnavailableError(f"Anthropic service error ({exc.status_code}).")
    return ProviderError("Unexpected Anthropic error.")


class AnthropicAPIProvider(AIProvider):
    kind = ProviderKind.ANTHROPIC_API
    billing_mode = BillingMode.API_KEY

    def __init__(self, api_key: str, model: str | None = None, *, http_client=None) -> None:
        self.model = model or DEFAULT_MODEL
        # api_key is passed explicitly so ambient credentials on the server are never used.
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=2, http_client=http_client
        )

    async def run_structured(self, request: AIRequest) -> AIResult:
        model = request.model or self.model
        params: dict = {
            "model": model,
            "max_tokens": request.max_output_tokens,
            "system": system_prompt(request),
            "messages": [{"role": "user", "content": user_prompt(request)}],
            "output_config": {
                "effort": "medium",
                "format": {"type": "json_schema", "schema": request.output_schema},
            },
            "timeout": request.timeout_seconds,
        }
        started = time.perf_counter()
        try:
            if model in _FALLBACK_MODELS:
                response = await self._client.beta.messages.create(
                    **params, betas=[_FALLBACK_BETA], fallbacks="default"
                )
            else:
                response = await self._client.messages.create(**params)
        except anthropic.AnthropicError as exc:
            raise map_error(exc) from exc
        latency = (time.perf_counter() - started) * 1000

        if response.stop_reason == "refusal":
            raise ProviderRefusedError("The model declined this request.")
        if response.stop_reason == "max_tokens":
            raise ProviderOutputError("The response was cut off at the output token limit.")
        text = next((b.text for b in response.content if b.type == "text"), None)
        try:
            output = json.loads(text or "")
        except ValueError as exc:
            raise ProviderOutputError("Anthropic returned invalid JSON.") from exc
        return AIResult(
            provider=self.kind,
            model=response.model,
            output=output,
            usage=TokenUsage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            ),
            latency_ms=latency,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        await self.list_models()
        return ProviderStatus.CONNECTED

    async def list_models(self) -> list[str]:
        """Free call (no tokens) that also proves the key works."""
        try:
            return [m.id async for m in self._client.models.list(limit=100)]
        except anthropic.AnthropicError as exc:
            raise map_error(exc) from exc

    async def get_usage_status(self) -> UsageStatus:
        # The API exposes rate-limit headers per response, not a remaining-quota endpoint.
        return UsageStatus(status=ProviderStatus.READY)
