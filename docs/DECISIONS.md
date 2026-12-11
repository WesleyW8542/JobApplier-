# Engineering decisions

Short ADR log. Status: **Accepted**, **Proposed** (decide at the named milestone), **Superseded**.

### D1 — Monorepo: `frontend/` + `backend/` at repo root — Accepted (M1)
One repo, two apps, shared `docs/`. Simple for one developer and for AI agents to navigate.

### D2 — Backend owns authentication; frontend is UI-only — Accepted (M2)
FastAPI issues an httpOnly, `SameSite=Lax` session cookie holding a random 256-bit token;
the DB stores only its SHA-256 (`sessions.token_hash`), so a DB leak doesn't yield live
sessions. Passwords use argon2id (`argon2-cffi`). Server-side sessions over JWTs because
logout and revocation must work instantly. *Alternative:* Auth.js in Next.js would force sharing
a JWT secret between Node and Python, with two places to get auth wrong. OAuth logins can later
hand off to the same backend session.
- **Same-origin API:** Next.js rewrites `/api/*` to FastAPI, so the cookie is first-party.
  `proxy.ts` does an optimistic cookie-presence redirect only; the backend authorizes everything.
- **CSRF:** SameSite=Lax + backend rejects unsafe requests whose `Origin` isn't allowlisted.
- **Brute force:** 5 failures → 15-minute lockout per account; unknown emails still run argon2
  so timing doesn't reveal registered emails. Trade-off: an attacker can lock out a known email
  temporarily; per-IP rate limiting is planned for M17.
- **Re-authentication:** `POST /api/auth/reauth` + `RecentAuthDep` (5-minute window) is ready for
  credential reveal and export (M10, M13).

### D12 — Profile writes are full replacement (PUT) — Accepted (M2)
The profile editor saves the whole document; child lists (education, experience, projects) are
deleted and re-inserted *for the session user only*, ignoring client-sent IDs. Simpler than
per-item PATCH and immune to ID-smuggling across users. Revisit if profiles get large or need
concurrent edits.

### D13 — Use 127.0.0.1, not localhost, for local services — Accepted (M2)
On Windows, `localhost` resolves to IPv6 `::1` first; Docker publishes IPv4 only, so every new
DB connection waited ~2 s. Switching to 127.0.0.1 cut the test suite from 73 s to 4 s.

### D3 — Task queue — Proposed (M14)
Celery does not officially support Windows, and the local worker *must* run on the
Windows host (Playwright windows, the user's Claude Code and Codex logins). Options: (a) Celery
with workers in Docker plus `--pool=solo` locally; (b) a Postgres-backed queue
(`SELECT … FOR UPDATE SKIP LOCKED`, e.g. Procrastinate), which removes Redis entirely
and makes tasks durable in the same DB. Leaning (b) for fewer moving parts. Redis
stays in `docker-compose.yml` until decided.

### D4 — One structured AI contract — Accepted (M1)
Providers implement only `run_structured`, `check_connection` and `get_usage_status`
(`services/ai/base.py`). Task operations (`generate_response`, `evaluate_job_match`,
…) are written once on top. Untrusted text travels in a separate field so adapters can
fence it. Errors are typed (`ProviderRateLimitedError`, `ProviderUsageExhaustedError`, …)
so the router can decide whether to pause or fall back.

### D5 — Claude Code integration model — Accepted (M1, per docs checked 2026-12-11)
Per [Claude Code legal & compliance](https://code.claude.com/docs/en/legal-and-compliance):
products built on the Agent SDK should use API keys; third parties may not offer
Claude.ai login or route requests through users' plan credentials, and may not collect
or store Claude session tokens. Running the *unmodified* `claude` binary that the end
user signed into themselves is allowed.
- **Local personal mode:** run the user's own installed `claude -p --output-format json`
  as a sandboxed subprocess (restricted cwd, tool allowlist, timeout). We never read its
  credentials. Usage draws from the user's plan limits ([help article](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)).
- **Hosted / public mode:** each user brings their own Anthropic API key (or a supported
  cloud-provider credential). No shared key and no intermediated billing.

### D6 — Codex integration model — Accepted (M1, re-verify at M5)
- **Local:** user's own `codex exec` (non-interactive) / Codex SDK, signed in with their
  ChatGPT account through Codex's own login.
- **Hosted:** [Sign in with ChatGPT](https://developers.openai.com/siwc/quickstart) for third-party apps is a limited
  partner trial (open-source/local apps have a documented path). Until we qualify, hosted
  users bring an OpenAI API key.

### D7 — Email integration scopes — Accepted (M1, re-verify at M11)
Gmail reading needs `gmail.readonly` (a **restricted** scope: public apps that store or
transmit the data need Google verification plus an annual CASA security assessment).
For personal use, run the Google OAuth app in *Testing* status with your own
account as a test user (refresh tokens then expire after 7 days, so re-consent weekly).
Outlook uses Microsoft Graph delegated `Mail.Read` + `offline_access`.
See `EMAIL_INTEGRATION.md`.

### D8 — Credential vault: envelope encryption — Accepted (M1 design, built M10)
AES-256-GCM via `cryptography`. A per-user data key (DEK) encrypts credentials; the DEK
is stored wrapped by a key-encryption key (KEK) that lives outside the DB (Windows
Credential Manager via `keyring` locally, a secrets manager when hosted). No custom
crypto. See `CREDENTIAL_VAULT.md`.

### D9 — Dry run is the default operating mode — Accepted (M1)
`DEFAULT_OPERATING_MODE=dry_run`. Submission requires the user to switch modes.

### D10 — Synthetic data only in the repo — Accepted (M1)
Tests, fixtures and examples use fictional people and companies. `.gitignore` excludes
uploads, exports, browser state and `.env`.

### D11 — Next.js 16 with Cache Components — Accepted (M1)
Kept the `create-next-app` defaults (`cacheComponents`, Turbopack, Tailwind 4). Live
backend data is fetched in client components until auth lands (M2), so static pages stay
prerendered.
