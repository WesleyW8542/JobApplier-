"""The user's own Claude Code CLI (`claude -p`), signed in with their own plan (D5).

Allowed only for local, personal use: we run the unmodified binary the user installed and
signed into, never read its credentials, and never offer this in a hosted deployment.
Bare mode is not used because it ignores the subscription login.
"""

import json
import time
from datetime import UTC, datetime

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
    ProviderStatus,
    ProviderUsageExhaustedError,
    TokenUsage,
    UsageStatus,
)
from app.services.ai.prompting import parse_json_object, system_prompt, user_prompt
from app.services.ai.providers.cli import is_batch_shim, resolve_command, run_cli


def classify_cli_failure(text: str, product: str) -> ProviderError:
    """CLIs report failures as text. Match conservatively; default to a generic error."""
    lowered = text.lower()
    if any(s in lowered for s in ("usage limit", "out of credits", "quota", "limit reached")):
        return ProviderUsageExhaustedError(f"{product} usage limit reached for now.")
    if "rate limit" in lowered or "429" in lowered or "overloaded" in lowered:
        return ProviderRateLimitedError(f"{product} is rate limited.")
    if any(
        s in lowered
        for s in (
            "not logged in",
            "/login",
            "log in",
            "login",
            "unauthorized",
            "authentication",
            "401",
        )
    ):
        return ProviderAuthError(f"{product} isn't signed in. Run its login command.")
    return ProviderError(f"{product} failed to complete the request.")


class ClaudeCodeProvider(AIProvider):
    kind = ProviderKind.CLAUDE_CODE
    billing_mode = BillingMode.SUBSCRIPTION

    def __init__(
        self,
        model: str | None = None,
        *,
        command: list[str] | None = None,
        executable: str | None = None,
    ) -> None:
        self.model = model
        self._command = command
        self._executable = executable
        self.detail: str | None = None

    def _cmd(self) -> list[str]:
        return self._command or resolve_command(self._executable, "claude")

    async def run_structured(self, request: AIRequest) -> AIResult:
        cmd = self._cmd()
        shim = is_batch_shim(cmd[0])
        argv = [
            *cmd,
            "-p",
            "--output-format",
            "json",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--permission-mode",
            "dontAsk",
            "--max-turns",
            "3",
        ]
        if shim:
            # cmd.exe re-parses arguments of .cmd shims, so keep argv free of free text:
            # instructions and schema travel over stdin and we validate the JSON ourselves.
            argv += ["--disallowedTools", "*"]
            stdin = f"{system_prompt(request)}\n\n{user_prompt(request, include_schema=True)}"
        else:
            argv += [
                "--tools",
                "",
                "--system-prompt",
                system_prompt(request),
                "--json-schema",
                json.dumps(request.output_schema),
            ]
            stdin = user_prompt(request)
        if request.model or self.model:
            argv += ["--model", request.model or self.model]

        started = time.perf_counter()
        result, _ = await run_cli(argv, stdin_text=stdin, timeout=request.timeout_seconds)
        latency = (time.perf_counter() - started) * 1000
        try:
            payload = json.loads(result.stdout)
        except ValueError:
            raise classify_cli_failure(result.stdout + result.stderr, "Claude Code") from None
        if payload.get("is_error") or result.returncode != 0:
            raise classify_cli_failure(
                str(payload.get("result", "")) + result.stderr, "Claude Code"
            )

        output = payload.get("structured_output")
        if output is None:
            try:
                output = parse_json_object(str(payload.get("result", "")))
            except ValueError as exc:
                raise ProviderOutputError("Claude Code returned no structured output.") from exc
        usage = payload.get("usage") or {}
        return AIResult(
            provider=self.kind,
            model=request.model or self.model,
            output=output,
            # Cost is omitted on purpose: on a subscription it's an estimate, not a charge.
            usage=TokenUsage(
                input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens")
            ),
            latency_ms=latency,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        """`claude auth status` exits 0 when signed in. No tokens are used."""
        result, _ = await run_cli([*self._cmd(), "auth", "status"], stdin_text="", timeout=30)
        if result.returncode != 0:
            self.detail = "Not signed in. Run `claude` once and sign in with your plan."
            return ProviderStatus.AUTH_REQUIRED
        try:
            method = json.loads(result.stdout).get("authMethod")
        except ValueError:
            method = None
        self.detail = f"Signed in ({method})." if method else "Signed in."
        return ProviderStatus.CONNECTED

    async def get_usage_status(self) -> UsageStatus:
        # The CLI doesn't expose remaining plan usage in a stable, scriptable way.
        return UsageStatus(status=ProviderStatus.READY, detail="Plan usage isn't reported.")
