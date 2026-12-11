"""Provider-agnostic AI contract.

Every AI engine (Claude Code CLI, Codex CLI, OpenAI API, Anthropic API, Gemini API,
local models) implements ``AIProvider``. The rest of the application only ever sees
``AIRequest`` / ``AIResult`` and the error types below, so switching providers never
touches business logic.

Task-level operations from the spec (``evaluate_job_match`` in M7,
``generate_response`` / ``validate_generated_answer`` in M9, ...) are written once, on top
of ``AIRouter.run`` (``services/ai/router.py``), when the feature that needs them lands.
Adapters therefore stay small: they only translate one structured request into one
provider call. The router validates every output against ``output_schema`` again, so an
adapter bug can never pass malformed data downstream.

Security rules for implementers (see docs/SECURITY.md):
* ``AIRequest`` content is the *only* data a provider may see. Never pass passwords,
  OAuth tokens, cookies, verification codes or whole mailboxes.
* Untrusted external text (job postings, emails, web pages) goes in
  ``untrusted_context``, never in ``instructions``, so adapters can fence it.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ProviderKind(StrEnum):
    CLAUDE_CODE = "claude_code"
    CODEX = "codex"
    OPENAI_API = "openai_api"
    ANTHROPIC_API = "anthropic_api"
    GEMINI_API = "gemini_api"
    LOCAL = "local"


class BillingMode(StrEnum):
    """How usage is paid for. Fallback must never silently move SUBSCRIPTION -> API_KEY."""

    SUBSCRIPTION = "subscription"  # the user's own plan, via the provider's official login
    API_KEY = "api_key"  # pay-per-use with the user's own key
    LOCAL = "local"  # free local inference


class ProviderStatus(StrEnum):
    READY = "ready"
    CONNECTED = "connected"
    NOT_INSTALLED = "not_installed"
    AUTH_REQUIRED = "auth_required"
    RATE_LIMITED = "rate_limited"
    USAGE_EXHAUSTED = "usage_exhausted"
    CONNECTION_FAILED = "connection_failed"
    UNSUPPORTED_AUTH = "unsupported_auth"


class AIRequest(BaseModel):
    task: str = Field(description="Stable task name, e.g. 'generate_short_answer'.")
    instructions: str = Field(description="Trusted instructions written by our own code.")
    untrusted_context: str = Field(
        default="", description="External content (job post, form text). Treated as data."
    )
    output_schema: dict[str, Any] = Field(description="JSON Schema the response must satisfy.")
    model: str | None = None
    max_output_tokens: int = 2000
    timeout_seconds: float = 120.0


class TokenUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None  # None = provider did not report it


class AIResult(BaseModel):
    provider: ProviderKind
    model: str | None
    output: dict[str, Any]
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float
    created_at: datetime


class UsageStatus(BaseModel):
    """What the provider reliably reports. Unknown values stay None: never estimate them."""

    status: ProviderStatus
    remaining_requests: int | None = None
    resets_at: datetime | None = None
    detail: str | None = None


# --- Errors the router uses to decide on pause / fallback -------------------------


class ProviderError(Exception):
    """Base class. ``retryable`` tells the router whether a bounded retry makes sense."""

    retryable: bool = False


class ProviderNotInstalledError(ProviderError):
    pass


class ProviderAuthError(ProviderError):
    pass


class ProviderRateLimitedError(ProviderError):
    retryable = True

    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ProviderUsageExhaustedError(ProviderError):
    pass


class ProviderTimeoutError(ProviderError):
    retryable = True


class ProviderOutputError(ProviderError):
    """The provider answered but the output failed schema validation."""

    retryable = True


class ProviderUnavailableError(ProviderError):
    """Network failure, provider outage or overload."""


class ProviderRefusedError(ProviderError):
    """The model declined the request."""


class ProviderRequestError(ProviderError):
    """The provider rejected the request itself (unknown model, invalid parameter)."""


class AIProvider(ABC):
    kind: ProviderKind
    billing_mode: BillingMode

    @abstractmethod
    async def run_structured(self, request: AIRequest) -> AIResult:
        """Run one request and return output that validates against ``output_schema``."""

    @abstractmethod
    async def check_connection(self) -> ProviderStatus:
        """Cheap readiness probe: installed, authenticated, reachable."""

    @abstractmethod
    async def get_usage_status(self) -> UsageStatus:
        """Report usage only as far as the provider exposes it reliably."""
