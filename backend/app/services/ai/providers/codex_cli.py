"""The user's own Codex CLI (`codex exec`), signed in with their ChatGPT plan (D6).

Runs read-only (`--sandbox read-only`), ephemeral (no session files), outside any git
repository, with the JSON Schema passed as a file. Local, personal use only.
"""

import json
import time
from datetime import UTC, datetime

from app.services.ai.base import (
    AIProvider,
    AIRequest,
    AIResult,
    BillingMode,
    ProviderKind,
    ProviderOutputError,
    ProviderStatus,
    TokenUsage,
    UsageStatus,
)
from app.services.ai.prompting import parse_json_object, system_prompt, user_prompt
from app.services.ai.providers.claude_code import classify_cli_failure
from app.services.ai.providers.cli import resolve_command, run_cli

SCHEMA_FILE = "output-schema.json"
LAST_MESSAGE_FILE = "last-message.txt"


def _events(stdout: str) -> list[dict]:
    events = []
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    return events


class CodexCLIProvider(AIProvider):
    kind = ProviderKind.CODEX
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
        return self._command or resolve_command(self._executable, "codex")

    async def run_structured(self, request: AIRequest) -> AIResult:
        argv = [
            *self._cmd(),
            "exec",
            "--json",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--ephemeral",
            "--output-schema",
            SCHEMA_FILE,
            "-o",
            LAST_MESSAGE_FILE,
        ]
        if request.model or self.model:
            argv += ["-m", request.model or self.model]
        argv.append("-")  # prompt from stdin
        stdin = f"{system_prompt(request)}\n\n{user_prompt(request)}"

        started = time.perf_counter()
        result, last_message = await run_cli(
            argv,
            stdin_text=stdin,
            timeout=request.timeout_seconds,
            files={SCHEMA_FILE: json.dumps(request.output_schema)},
            read_back=LAST_MESSAGE_FILE,
        )
        latency = (time.perf_counter() - started) * 1000
        events = _events(result.stdout)
        failure = next((e for e in events if e.get("type") in ("turn.failed", "error")), None)
        if failure is not None or result.returncode != 0:
            raise classify_cli_failure(json.dumps(failure or {}) + result.stderr, "Codex")
        if not last_message:
            raise ProviderOutputError("Codex returned no final message.")
        try:
            output = parse_json_object(last_message)
        except ValueError as exc:
            raise ProviderOutputError("Codex returned invalid JSON.") from exc

        usage: dict = {}
        for e in events:
            if e.get("type") == "turn.completed" and isinstance(e.get("usage"), dict):
                usage = e["usage"]
        return AIResult(
            provider=self.kind,
            model=request.model or self.model,
            output=output,
            usage=TokenUsage(
                input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens")
            ),
            latency_ms=latency,
            created_at=datetime.now(UTC),
        )

    async def check_connection(self) -> ProviderStatus:
        result, _ = await run_cli([*self._cmd(), "login", "status"], stdin_text="", timeout=30)
        if result.returncode != 0:
            self.detail = "Not signed in. Run `codex login` and sign in with ChatGPT."
            return ProviderStatus.AUTH_REQUIRED
        first_line = (result.stdout or result.stderr).strip().splitlines()[:1]
        # Show the CLI's own one-line summary, but never anything that looks like a key.
        summary = first_line[0][:120] if first_line and "sk-" not in first_line[0] else ""
        self.detail = summary or "Signed in."
        return ProviderStatus.CONNECTED

    async def get_usage_status(self) -> UsageStatus:
        return UsageStatus(status=ProviderStatus.READY, detail="Plan usage isn't reported.")
