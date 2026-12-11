"""Google Gemini API with the user's own API key (official ``google-genai`` SDK)."""

import json
import time
from datetime import UTC, datetime

from google import genai
from google.genai import errors, types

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
    TokenUsage,
    UsageStatus,
)
from app.services.ai.prompting import system_prompt, user_prompt


def map_error(exc: Exception) -> ProviderError:
    if isinstance(exc, errors.APIError):
        code = exc.code or 0
        if code in (401, 403):
            return ProviderAuthError("Google rejected the API key.")
        if code == 429:
            return ProviderRateLimitedError("Gemini rate limit or free-tier quota reached.")
        if code in (400, 404, 413, 422):
            return ProviderRequestError(f"Gemini rejected the request ({code}).")
        if code == 504:
            return ProviderTimeoutError("Gemini request timed out.")
        return ProviderUnavailableError(f"Gemini service error ({code}).")
    if isinstance(exc, TimeoutError):
        return ProviderTimeoutError("Gemini request timed out.")
    return ProviderUnavailableError("Couldn't reach the Gemini API.")


class GeminiAPIProvider(AIProvider):
    kind = ProviderKind.GEMINI_API
    billing_mode = BillingMode.API_KEY

    def __init__(self, api_key: str, model: str | None = None, *, http_options=None) -> None:
        self.model = model
        self._client = genai.Client(api_key=api_key, http_options=http_options)

    async def run_structured(self, request: AIRequest) -> AIResult:
        model = request.model or self.model
        if not model:
            raise ProviderRequestError("Choose a Gemini model in AI provider settings.")
        config = types.GenerateContentConfig(
            system_instruction=system_prompt(request),
            response_mime_type="application/json",
            response_json_schema=request.output_schema,
            max_output_tokens=request.max_output_tokens,
            http_options=types.HttpOptions(timeout=int(request.timeout_seconds * 1000)),
        )
        started = time.perf_counter()
        try:
            response = await self._client.aio.models.generate_content(
                model=model, contents=user_prompt(request), config=config
            )
        except Exception as exc:  # the SDK raises several unrelated types
            raise map_error(exc) from exc
        latency = (time.perf_counter() - started) * 1000

        candidate = (response.candidates or [None])[0]
        reason = str(getattr(candidate, "finish_reason", "") or "")
        if response.prompt_feedback is not None and response.prompt_feedback.block_reason:
            raise ProviderRefusedError("Gemini blocked this request.")
        if reason.endswith(("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII")):
            raise ProviderRefusedError("Gemini declined this request.")
        if reason.endswith("MAX_TOKENS"):
            raise ProviderOutputError("The response was cut off at the output token limit.")
        try:
            output = json.loads(response.text or "")
        except ValueError as exc:
            raise ProviderOutputError("Gemini returned invalid JSON.") from exc
        meta = response.usage_metadata
        return AIResult(
            provider=self.kind,
            model=model,
            output=output,
            usage=TokenUsage(
                input_tokens=meta.prompt_token_count if meta else None,
                output_tokens=meta.candidates_token_count if meta else None,
            ),
            latency_ms=latency,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        await self.list_models()
        return ProviderStatus.CONNECTED

    async def list_models(self) -> list[str]:
        try:
            names = []
            async for m in await self._client.aio.models.list():
                actions = m.supported_actions or []
                if "generateContent" in actions and m.name:
                    names.append(m.name.removeprefix("models/"))
            return sorted(names)
        except Exception as exc:
            raise map_error(exc) from exc

    async def get_usage_status(self) -> UsageStatus:
        return UsageStatus(status=ProviderStatus.READY)
