# AI providers

Contract: `backend/app/services/ai/base.py` (see DECISIONS D4–D6). Policy sources
checked **2026-12-11**. Re-verify before M5, because they changed several times in 2026.

| Provider | Auth | Billing | Local | Hosted | Status |
|---|---|---|---|---|---|
| Claude Code CLI | User's own `claude` login (official flow) | User's plan limits | ✅ | ❌ (not allowed for third-party apps) | ⏳ M5 |
| Anthropic API | User's own API key | Pay per use | ✅ | ✅ | ⏳ M5 |
| Codex CLI / SDK | User's own ChatGPT login via Codex | User's plan | ✅ | Only via OpenAI partner program | ⏳ M5 |
| OpenAI API | User's own API key | Pay per use | ✅ | ✅ | ⏳ M5 |
| Gemini API | User's own API key | Free tier / pay | ✅ | ✅ | ⏳ M5 |
| Ollama / LM Studio | none | Free | ✅ | — | Optional |

## Rules
- We never read, copy or store Claude.ai or ChatGPT session credentials. The CLI owns them.
- Subprocess providers run with: a temp working dir containing only the task input, a
  tool allowlist that is empty or read-only, no network tools, a hard timeout, and JSON output.
- Fallback switches provider only if the user authorized that fallback. A switch from
  subscription to API-key billing needs explicit consent. Every switch is logged and reported.
- Usage display shows only what the provider reports. Unknown values display as "unavailable".
- Status values: `ready, connected, not_installed, auth_required, rate_limited,
  usage_exhausted, connection_failed, unsupported_auth`.

## Sources
- https://code.claude.com/docs/en/legal-and-compliance
- https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan
- https://developers.openai.com/codex/auth · https://developers.openai.com/codex/app-server
- https://developers.openai.com/siwc/quickstart
