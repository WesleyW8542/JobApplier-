# AI providers

Contract: `backend/app/services/ai/base.py`; policy in `router.py` (DECISIONS D4–D6, D18).
Policy sources and CLI flags re-checked **2026-12-11** (M5).

| Provider | Auth | Billing | Local | Hosted | Status |
|---|---|---|---|---|---|
| Claude Code CLI | User's own `claude` login (official flow) | User's plan limits | ✅ | ❌ (not allowed for third-party apps) | ✅ M5 |
| Anthropic API | User's own API key | Pay per use | ✅ | ✅ | ✅ M5 (default `claude-opus-5-5`) |
| Codex CLI | User's own ChatGPT login via Codex | User's plan | ✅ | Only via OpenAI partner program | ✅ M5 |
| OpenAI API | User's own API key | Pay per use | ✅ | ✅ | ✅ M5 (Responses API, strict schema) |
| Gemini API | User's own API key | Free tier / pay | ✅ | ✅ | ✅ M5 |
| Ollama | none | Free | ✅ | — | ✅ M5 |

## Rules
- We never read, copy or store Claude.ai or ChatGPT session credentials. The CLI owns them.
- Subprocess providers run with: a temp working dir containing only the task input, a
  tool allowlist that is empty or read-only, no network tools, a hard timeout, and JSON output.
- Fallback switches provider only if the user authorized that fallback. A switch from
  subscription to API-key billing needs explicit consent. Every switch is logged and reported.
- Usage display shows only what the provider reports. Unknown values display as "unavailable".
- Status values: `ready, connected, not_installed, auth_required, rate_limited,
  usage_exhausted, connection_failed, unsupported_auth`.

## Simple setup: "Log in" and the daily budget (post-M17, D36)
- **Log in with Claude / ChatGPT:** calls `POST /api/ai/providers/{claude_code|codex}/connect`.
  - **Already signed in** (`claude auth status`, `codex login status`): the provider is
    switched on.
  - **Not signed in:** the server starts the CLI's own sign-in (`claude auth login
    --claudeai` / `codex login`) in its own console window. That opens Anthropic's or
    OpenAI's page in the browser. The page then polls `/check` and calls `connect` again
    once signed in.
  - **Safety:** the sign-in's output is never read, and its environment is the same
    allowlist (no API keys, so it can't fall back to paid billing). It's local-only, one
    sign-in per CLI at a time, and killed after 10 minutes.
- **Disconnect** only switches the provider off in JobApplier. It never runs a CLI logout,
  which would also sign the user out of their editor.
- **Finding the CLI:** a configured path first, then `PATH`, then the newest official binary
  shipped by an editor extension (VS Code, Insiders, Cursor, Windsurf: Claude Code's
  `resources/native-binary/claude`, Codex's `bin/*/codex`) or `~/.local/bin/claude`.
- **Daily budget:**
  - The usage slider (10–100%) caps all AI requests per user per UTC day at that share of
    `AI_DAILY_REQUEST_BUDGET` (default 200). The router checks it before any provider runs
    (outcome `daily_budget`).
  - It's a share of a budget the app sets, not of the plan. The CLIs don't report remaining
    plan usage in a stable, scriptable way, so the app counts its own requests instead.

## Tasks using the router
| Task | Milestone | Input | Output |
|---|---|---|---|
| `evaluate_job_match` | 7 | Labelled candidate facts (no contact details or sensitive answers) + fenced posting | score, summary, cited strengths, gaps, recommendation |

## How a request runs
`claude -p --output-format json --json-schema … --tools "" --system-prompt … --strict-mcp-config
--no-session-persistence --permission-mode dontAsk --max-turns 3` (prompt on stdin; with an npm
`.cmd` shim on Windows the schema goes in the prompt instead and we validate the JSON).
`codex exec --json --sandbox read-only --skip-git-repo-check --ephemeral --output-schema FILE
-o FILE -`. Readiness checks use no tokens: `claude auth status`, `codex login status`, or the
provider's model list.

## Sources
- https://code.claude.com/docs/en/legal-and-compliance
- https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan
- https://developers.openai.com/codex/auth · https://developers.openai.com/codex/app-server
- https://developers.openai.com/siwc/quickstart
- https://code.claude.com/docs/en/cli-reference · https://code.claude.com/docs/en/headless
- https://learn.chatgpt.com/docs/non-interactive-mode
