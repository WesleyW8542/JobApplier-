"""OpenAI Responses API with the user's own API key (official ``openai`` SDK).

No default model: model names change often, so the user picks one from the list the
connection check returns. Structured output uses strict JSON Schema, which requires every
property to be listed in ``required`` and ``additionalProperties: false`` (our task
schemas follow that rule).
"""

import json
import time
from datetime import UTC, datetime

import openai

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


def map_error(exc: Exception) -> ProviderError:
    if isinstance(exc, openai.APITimeoutError):
        return ProviderTimeoutError("OpenAI request timed out.")
    if isinstance(exc, openai.APIConnectionError):
        return ProviderUnavailableError("Couldn't reach the OpenAI API.")
    if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
        return ProviderAuthError("OpenAI rejected the API key.")
    if isinstance(exc, openai.RateLimitError):
        # 429 covers both "slow down" and "out of credit"; the error code tells them apart.
        if getattr(exc, "code", None) == "insufficient_quota":
            return ProviderUsageExhaustedError("OpenAI account has no remaining quota.")
        return ProviderRateLimitedError("OpenAI rate limit reached.")
    if isinstance(exc, openai.APIStatusError):
        if exc.status_code in (400, 404, 413, 422):
            return ProviderRequestError(f"OpenAI rejected the request ({exc.status_code}).")
        return ProviderUnavailableError(f"OpenAI service error ({exc.status_code}).")
    return ProviderError("Unexpected OpenAI error.")


class OpenAIAPIProvider(AIProvider):
    kind = ProviderKind.OPENAI_API
    billing_mode = BillingMode.API_KEY

    def __init__(self, api_key: str, model: str | None = None, *, http_client=None) -> None:
        self.model = model
        self._client = openai.AsyncOpenAI(api_key=api_key, max_retries=2, http_client=http_client)

    async def run_structured(self, request: AIRequest) -> AIResult:
        model = request.model or self.model
        if not model:
            raise ProviderRequestError("Choose an OpenAI model in AI provider settings.")
        started = time.perf_counter()
        try:
            response = await self._client.responses.create(
                model=model,
                instructions=system_prompt(request),
                input=user_prompt(request),
                max_output_tokens=request.max_output_tokens,
                store=False,  # don't keep application content on OpenAI's side
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "result",
                        "schema": request.output_schema,
                        "strict": True,
                    }
                },
                timeout=request.timeout_seconds,
            )
        except openai.OpenAIError as exc:
            raise map_error(exc) from exc
        latency = (time.perf_counter() - started) * 1000

        for item in response.output or []:
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise ProviderRefusedError("The model declined this request.")
        if response.status == "incomplete":
            raise ProviderOutputError("The response was cut off before it finished.")
        try:
            output = json.loads(response.output_text or "")
        except ValueError as exc:
            raise ProviderOutputError("OpenAI returned invalid JSON.") from exc
        usage = response.usage
        return AIResult(
            provider=self.kind,
            model=response.model,
            output=output,
            usage=TokenUsage(
                input_tokens=usage.input_tokens if usage else None,
                output_tokens=usage.output_tokens if usage else None,
            ),
            latency_ms=latency,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        await self.list_models()
        return ProviderStatus.CONNECTED

    async def list_models(self) -> list[str]:
        try:
            return sorted([m.id async for m in self._client.models.list()])
        except openai.OpenAIError as exc:
            raise map_error(exc) from exc

    async def get_usage_status(self) -> UsageStatus:
        return UsageStatus(status=ProviderStatus.READY)
