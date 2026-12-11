"""Deterministic provider for tests: replays scripted outputs or errors, records requests."""

from collections.abc import Callable
from datetime import UTC, datetime

from app.services.ai.base import (
    AIProvider,
    AIRequest,
    AIResult,
    BillingMode,
    ProviderKind,
    ProviderStatus,
    TokenUsage,
    UsageStatus,
)

Step = dict | Exception | Callable[[AIRequest], dict]


class FakeProvider(AIProvider):
    def __init__(
        self,
        kind: ProviderKind,
        billing_mode: BillingMode,
        script: list[Step],
        status: ProviderStatus = ProviderStatus.CONNECTED,
    ) -> None:
        self.kind = kind
        self.billing_mode = billing_mode
        self.script = list(script)
        self.requests: list[AIRequest] = []
        self.status = status
        self.detail: str | None = "Fake provider."

    async def run_structured(self, request: AIRequest) -> AIResult:
        self.requests.append(request)
        step = self.script.pop(0) if self.script else {}
        if isinstance(step, Exception):
            raise step
        output = step(request) if callable(step) else step
        return AIResult(
            provider=self.kind,
            model="fake-model",
            output=output,
            usage=TokenUsage(input_tokens=10, output_tokens=5),
            latency_ms=1.0,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        return self.status

    async def list_models(self) -> list[str]:
        return ["fake-model"]

    async def get_usage_status(self) -> UsageStatus:
        return UsageStatus(status=self.status)
