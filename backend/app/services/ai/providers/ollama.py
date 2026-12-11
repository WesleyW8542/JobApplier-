"""Local models through Ollama's REST API. Free; nothing leaves the machine."""

import json
import time
from datetime import UTC, datetime

import httpx

from app.services.ai.base import (
    AIProvider,
    AIRequest,
    AIResult,
    BillingMode,
    ProviderKind,
    ProviderNotInstalledError,
    ProviderOutputError,
    ProviderRequestError,
    ProviderStatus,
    ProviderTimeoutError,
    ProviderUnavailableError,
    TokenUsage,
    UsageStatus,
)
from app.services.ai.prompting import system_prompt, user_prompt


class OllamaProvider(AIProvider):
    kind = ProviderKind.LOCAL
    billing_mode = BillingMode.LOCAL

    def __init__(self, base_url: str, model: str | None = None, *, transport=None) -> None:
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url, timeout=timeout, transport=self._transport
        )

    async def run_structured(self, request: AIRequest) -> AIResult:
        model = request.model or self.model
        if not model:
            raise ProviderRequestError("Choose a local model in AI provider settings.")
        body = {
            "model": model,
            "stream": False,
            "format": request.output_schema,  # Ollama constrains output to the schema
            "options": {"num_predict": request.max_output_tokens},
            "messages": [
                {"role": "system", "content": system_prompt(request)},
                {"role": "user", "content": user_prompt(request, include_schema=True)},
            ],
        }
        started = time.perf_counter()
        try:
            async with self._client(request.timeout_seconds) as client:
                res = await client.post("/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("The local model timed out.") from exc
        except httpx.ConnectError as exc:
            raise ProviderNotInstalledError("Ollama isn't running on this computer.") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError("Couldn't reach Ollama.") from exc
        if res.status_code == 404:
            raise ProviderRequestError(f"Model “{model}” isn't installed in Ollama.")
        if res.status_code >= 400:
            raise ProviderUnavailableError(f"Ollama error ({res.status_code}).")
        latency = (time.perf_counter() - started) * 1000
        data = res.json()
        try:
            output = json.loads(data["message"]["content"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderOutputError("The local model returned invalid JSON.") from exc
        return AIResult(
            provider=self.kind,
            model=model,
            output=output,
            usage=TokenUsage(
                input_tokens=data.get("prompt_eval_count"),
                output_tokens=data.get("eval_count"),
                estimated_cost_usd=0.0,
            ),
            latency_ms=latency,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        await self.list_models()
        return ProviderStatus.CONNECTED

    async def list_models(self) -> list[str]:
        try:
            async with self._client(10) as client:
                res = await client.get("/api/tags")
            res.raise_for_status()
        except httpx.ConnectError as exc:
            raise ProviderNotInstalledError("Ollama isn't running on this computer.") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError("Couldn't reach Ollama.") from exc
        return sorted(m["name"] for m in res.json().get("models", []) if "name" in m)

    async def get_usage_status(self) -> UsageStatus:
        return UsageStatus(status=ProviderStatus.READY, detail="Local models have no usage limit.")
