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
