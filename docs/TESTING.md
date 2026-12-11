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
| Extraction (M3) | Synthetic resume and transcript text; false-positive traps (Spring semester, Go team) |
| Auth (M2) | Cookie flags, hashing, lockout, enumeration resistance, CSRF, revocation |
| Knowledge (M4) | Path rules and chunking as pure unit tests; FTS ranking and snippets against real Postgres; zip import with Obsidian folders, bad names, non-UTF-8 and zip-bomb cases |
| Answer library (M4) | Versioning and restore; company-specific answers never suggested for other companies |
| User isolation (M2+) | Two clients and users; cross-user reads and writes must fail; client IDs ignored |
| AI providers (M5) | `FakeProvider` drives router rules (order, consent, paid-fallback, retries, limits); SDK adapters run against `httpx2.MockTransport`; CLI adapters run `tests/fake_cli.py`, which reports its env/cwd/argv so tests prove the sandbox; no network, no tokens |
| Secrets (M5) | AES-GCM round trip, owner/purpose binding, tampering, prod requires `SECRETS_KEY`; keys never in responses or logs |
| Discovery (M6) | Adapters run against `httpx.MockTransport` with synthetic payloads shaped like the real APIs (`tests/discovery_fixtures.py`); identifier parsing rejects other hosts, userinfo tricks and path characters; dedup across sources, close/reopen, cooldown, filters and preferences against real Postgres; no network |
| Matching (M7) | Pure unit tests for posting signals (sponsorship phrasing both ways), eligibility per profile answer (unanswered = review), rules score and limited-evidence handling, AI request privacy (no contact details or sensitive answers) and grounding; API tests with a fake provider for blending, staleness, 409/503 handling, recommended filter, save/dismiss; isolation of matches between users following the same board |
| Automation (M8+) | Headless Chromium fills synthetic Greenhouse-, Lever- and Ashby-style forms served in memory. Tests cover populated fields and file contents, stopping at review, request deduplication, preview failure/retry, and owner-only access to drafts, events and screenshots. |
| Clarifications (M9) | Fake AI provider exercises evidence scoping, schema rejections, insufficient evidence and provider failures. API tests cover sensitive routing, deduplication, idempotent approval, answer-library reuse and cross-user isolation. Chromium verifies that resuming fills the approved answer. |
| Vault (M10) | Generated password policy, encrypted fields, recent authentication, audit trail, cross-user ciphertext rejection. |
| Email (M11) | Mock Google and Microsoft OAuth exchanges, PKCE, session-bound state, replay, refresh, missing scope, disconnect and owner isolation. |
| Portal practice (M12) | Chromium registration, deterministic verification against a mock mailbox, encrypted session reuse and expiry, rejected logins and CAPTCHA/MFA/rate-limit pauses. Tests reject unsupported URLs and cross-user access. |
