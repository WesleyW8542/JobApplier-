# Testing

All test data is synthetic. No real credentials, mailboxes or job applications.

## Backend (pytest)
```powershell
cd backend
.\.venv\Scripts\python -m playwright install --only-shell chromium
.\.venv\Scripts\python -m pytest          # all tests
.\.venv\Scripts\ruff check .              # lint
```
Requires Postgres (`docker compose up -d`). Tests create a separate `jobapplier_test` database,
build it with the real Alembic migrations, and truncate tables after each test. Override with
`TEST_DATABASE_URL`. Settings use `_env_file=None`, so a developer's `.env` is never read.
Helpers: `make_client(app)` gives an independent browser (own cookies), and `register(client, email)` creates a user.

## Frontend
```powershell
cd frontend
npm run lint
npm run typecheck    # next typegen && tsc --noEmit
npm run build
```

## Test plan by area (grows per milestone)
| Area | Approach |
|---|---|
| Redaction | Parametrized synthetic secrets must never survive `redact()` |
| Dedup | Fingerprint equivalence and non-equivalence cases |
| Documents (M3) | Synthetic PDF and DOCX built in code (`tests/doc_factory.py`); bad-file rejection; storage in `tmp_path`; apply-merge rules |
| Extraction (M3, extended post-M17) | Synthetic resume and transcript text; false-positive traps (Spring semester, Go team); experience in one-line, two-line, pipe and single-term layouts, wrapped bullets, no invented months for bare years, projects with links and technologies; apply merges without duplicates; re-read is owner-scoped |
| Locations (post-M17) | State names and codes as whole words (Chicago and Canada aren't California; Washington isn't DC); Python and SQL filters agree on the same postings |
| AI sign-in and budget (post-M17) | Connect when already signed in vs. sign-in launched (launcher stubbed, never a real window); missing CLI; API providers and hosted mode refused; newest bundled binary found; daily cap blocks before any provider runs; the advanced form doesn't reset the percentage; first settings loads race safely |
| Pay (post-M17) | Posted-pay formats from Lever, Ashby and descriptions; funding and revenue figures and other currencies ignored; minimum-pay eligibility; salary-expectation detection versus pay-history questions; tailored answers never below the minimum and never saved to the answer library |
| Auth (M2) | Cookie flags, hashing, lockout, enumeration resistance, CSRF, revocation |
| Knowledge (M4) | Path rules and chunking as pure unit tests; FTS ranking and snippets against real Postgres; zip import with Obsidian folders, bad names, non-UTF-8 and zip-bomb cases |
| Answer library (M4) | Versioning and restore; company-specific answers never suggested for other companies |
| User isolation (M2+) | Two clients and users; cross-user reads and writes must fail; client IDs ignored |
| AI providers (M5) | `FakeProvider` drives router rules (order, consent, paid-fallback, retries, limits); SDK adapters run against `httpx2.MockTransport`; CLI adapters run `tests/fake_cli.py`, which reports its env/cwd/argv so tests prove the sandbox; no network, no tokens |
| Secrets (M5) | AES-GCM round trip, owner/purpose binding, tampering, prod requires `SECRETS_KEY`; keys never in responses or logs |
| Discovery (M6) | Adapters run against `httpx.MockTransport` with synthetic payloads shaped like the real APIs (`tests/discovery_fixtures.py`); Jobright README tables (continuation rows, escaped pipes, lookalike and non-https links, stale rows, year inference); identifier parsing rejects other hosts, userinfo tricks and path characters; dedup across sources, close/reopen, cooldown, filters and preferences against real Postgres; no network |
| Matching (M7) | Pure unit tests for posting signals (sponsorship phrasing both ways), eligibility per profile answer (unanswered = review), rules score and limited-evidence handling, AI request privacy (no contact details or sensitive answers) and grounding; API tests with a fake provider for blending, staleness, 409/503 handling, recommended filter, save/dismiss; isolation of matches between users following the same board |
| Automation (M8+) | Headless Chromium fills synthetic Greenhouse-, Lever- and Ashby-style forms served in memory. Tests cover populated fields and file contents, stopping at review, request deduplication, preview failure/retry, and owner-only access to drafts, events and screenshots. Local copies of Greenhouse, Lever, Ashby and Workday forms cover answer planning, demographic declines, consent boxes, success detection and security-check hand-off. Live tests cover the preview network policy, preview-signature recheck and the separate Autonomous opt-in. No live employer form is submitted. |
| Clarifications (M9) | Fake AI provider exercises evidence scoping, schema rejections, insufficient evidence and provider failures. API tests cover sensitive routing, deduplication, idempotent approval, answer-library reuse and cross-user isolation. Chromium verifies that resuming fills the approved answer. |
| Vault (M10) | Generated password policy, encrypted fields, recent authentication, audit trail, cross-user ciphertext rejection. |
| Email (M11) | Mock Google and Microsoft OAuth exchanges, PKCE, session-bound state, replay, refresh, missing scope, disconnect and owner isolation. |
| Credential transfer (M13) | Backup round trip, wrong passphrase, tampered header, oversized KDF cost; Bitwarden CSV/JSON, 1PUX (built in the test), 1Password and browser CSV; encrypted-export refusal; hostile files (`javascript:` URLs, fake zips, missing columns); preview/confirm with duplicates and partial selection; re-auth gate; audit rows; exports contain only the owner's logins |
| Automation (M14) | Postgres queue: idempotent enqueue, `SKIP LOCKED` with a row held by another session, backoff then final failure, lease recovery, per-user and global pause, a pause pressed mid-task; scheduler runs once per slot and skips paused/disabled users; full discover → match → AI score pipeline with mock boards and a fake provider, daily caps across runs, no-provider failure without retry, drafts reach the Chromium preview and are never submitted; unknown and crashing tasks fail safely; API validation, run-now dedupe, CSRF; isolation |
| Reports (M15) | DST-correct scheduling, settings validation, once-per-day queuing, report content and a check that a saved password, portal username, question text and email never appear; preview stores nothing; SMTP delivery with a fake server (STARTTLS, login, text/plain, own address), recorded failure and retry without leaking the SMTP password, plaintext SMTP refused; urgent alerts once an hour, can be turned off; automation pause doesn't hold reports; text flattening; isolation |
| Recruitment mail (M16) | Rule categories with precedence, deadline extraction (rollover, six-month window, relative "within N days"), scam signals, conservative application matching; fake Gmail and Graph servers: keyword query, token refresh, HTML bodies, attachments skipped, verification and non-recruitment mail dropped, dedup across syncs, link host validation, 429 and revoked-consent handling; user corrections and clearing; hourly worker sync; recruitment section in reports and urgent alerts (no email text); disconnect cascades; isolation |
| Production (M17) | Mode changes need recent auth and respect the server ceiling; Review submits to the practice portal once (replay and new-request idempotency, daily limit, unready and missing-field refusal); Chromium practice form refuses incomplete submissions; Autonomous submits within the limit and Review-mode automation never submits; OpenAPI route sweep for authentication; security headers; per-IP limits and spoofed `X-Forwarded-For`; account deletion removes every user-owned row and file |
| Portal practice (M12) | Chromium registration, deterministic verification against a mock mailbox, encrypted session reuse and expiry, rejected logins and CAPTCHA/MFA/rate-limit pauses. Tests reject unsupported URLs and cross-user access. |
