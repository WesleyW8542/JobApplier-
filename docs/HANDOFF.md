# Handoff

_Last updated: 2026-12-11, end of Milestone 20 (application state machine)._

## State
Milestones 1–17 are implemented. Phase 2, the autonomous internship agent (M18–M27), is
planned in ROADMAP.md. Start with AUDIT.md: it lists the measured root causes, so a new
session doesn't need to re-read the codebase. M19 (screening on full postings) and M20 (application state machine)
are done: see DECISIONS.md "Eligibility screening on full postings" and "Application states".
Change an application's status only through `applications/states.move`. Next is M21, the
browser automation overhaul.

## Live employer submissions

EMPLOYER_SUBMISSION selects live employer forms. Practice previews cannot be submitted
in live mode, and changed answers must be previewed again. A practice Autonomous
opt-in does not authorize live automatic sending. Workday redirects users to manual
application because its sign-in prevents a read-only preview.
Security checks and CAPTCHAs end the run as Action needed with an employer link.
The adapters were validated against local copies of each form. Supervise the first live
submissions in Review mode. Submit needs a signed-in session, not a fresh password;
the mode change is the password-protected step.
Employer sites and live Workday are filled by the general reader with account creation
(shared vault password) and Gmail verification. They always wait for the user's Submit.
The general reader was validated only against `replicas/site.html`; expect failures on
some real sites and adjust per site.


## Starting applications

Automation's Start applying panel saves optional answer-writing instructions and queues
discovery using saved preferences, followed sources, and the account's approved mode.
Instructions can guide answer wording. They do not change eligibility or submission rules.


## Scheduled application summaries

Reports can run daily at a local hour or at a repeating hourly interval. The worker records
the covered period and keeps the summary in the app. SMTP delivery remains optional.


## Autonomous submissions

Autonomous mode can submit clean, eligible previews within the account's daily limit.
Workers reserve submission slots under a per-account settings lock and recheck mode
before submitting. Local practice targets are the default.


## Automation review alerts

In Review mode, enabling automation in the app also selects draft preparation. Users can
clear it to run discovery only. The header links to a ready preview when a decision is due.


## Review mode

The mode form renders the password confirmation as a sibling so the two forms submit
independently. The Automation page shows the save confirmation after status refresh.


## Workspace navigation

Overview links to Jobs, Applications, and Questions. Settings groups connections,
automation, reports, and application materials. Existing page URLs still work.


## Open-ended answer drafts

Clarifications can draft from confirmed Profile experience, projects, and skills.
Company-interest questions also require details from the employer's stored posting.
Composed drafts have a separate review status so the worker keeps them pending.


## Application email updates

Email Connections shows the Gmail OAuth setup steps and exact callback URL. Configure outgoing
SMTP separately using EMAIL_SETUP.md.
Reports include recent submission details and send review alerts via the existing worker.
Automatic registration verification is wired to the practice portal. Real employer
verification requires a portal-specific integration and authorization.


## AI sign-in

Provider checks commit the configuration row before awaiting the CLI. Keep this boundary
when changing sign-in flows, since overlapping checks can otherwise block the event loop.


## Internship discovery

Jobs offers an Internship track filter. Under Boards you follow, add GitHub feeds and
direct employer boards. Each GitHub tracker lists example roles to help users choose.
Internship tracks start with jobs first seen in the last 24 hours.
Use the separate verified posting-date filter to find employer-confirmed recent postings.
Followed sources use the existing live checks while Jobs is open and scheduled discovery
when configured. Apply the latest Alembic migration before starting the updated backend.


## Environment notes (Windows 11 dev box)
- Docker Desktop running; `docker compose up -d` gives Postgres 17 + pgvector and Redis.
- Use `127.0.0.1` for local services (see D13).
- Backend venv `backend/.venv` (Python 3.13). Migrations: `.\.venv\Scripts\alembic upgrade head`.
- Tests auto-create and migrate the `jobapplier_test` DB (needs Postgres running).
- Node 26 at `C:\Program Files\nodejs`; winget at `%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe`.

## How auth fits together
Browser → Next.js `/api/*` rewrite → FastAPI. Cookie `ja_session` (httpOnly). Private routes
depend on `AuthDep` (`app/api/deps.py`); sensitive ones will use `RecentAuthDep`. Services
take `user_id` explicitly. Add an isolation test in `tests/test_isolation.py` for every new
private resource.

## Documents (M3) in brief
`services/documents/`: `parsing.py` (type detection, text), `extraction.py` (suggestions),
`skills.py` (dictionary), `storage.py` (`FileStorage`), `service.py` (lifecycle + apply).
Tests build synthetic PDFs and DOCX in `tests/doc_factory.py`; test uploads go to `tmp_path`.
Agent tip: when running servers for manual checks, use spare ports (e.g. 8100) since the owner
often has 3000 and 8000 running, and verify the process exits after stopping it.

## Knowledge base (M4) in brief
`services/knowledge/`: `paths.py` (path rules), `chunking.py` (heading chunks),
`retrieval.py` (`retrieve()` = FTS, the function M9 will call), `service.py` (CRUD, zip
import, templates in `templates/`). `services/answers/` holds the answer library. Chunks are
rebuilt on every save; the `search` columns are generated by Postgres, never written.

## AI providers (M5) in brief
`services/ai/`: `base.py` (contract + errors), `prompting.py` (fencing), `registry.py`
(catalog + factory), `router.py` (policy: order, consent, retries, limits, records),
`service.py` (configs, encrypted keys, usage), `providers/` (one file per provider, `cli.py`
sandbox, `fake.py`). Features call `request.app.state.ai_router.run(db, user_id, AIRequest)`
and handle `NoProviderConfiguredError` / `AIUnavailableError` by pausing, not failing.
Secrets: `core/crypto.py`; dev key file `secrets/app.key` (gitignored, created on first start).
Tests replace the router factory with `FakeProvider`s; CLI tests use `tests/fake_cli.py`.

## Job discovery (M6) in brief
`services/discovery/`: `base.py` (`NormalizedJob`, fingerprint, adapter contract),
`sources/` (one adapter per board type + `common.py`: bounded `fetch_json`, `html_to_text`),
`service.py` (`parse_identifier`, sources, `fetch_source` with shared cooldown, `upsert_board`,
`list_jobs` visibility via EXISTS on refs joined to the user's enabled sources). `jobs` and
`job_source_refs` are shared (no user_id); never expose them without the visibility filter.
Tests inject `app.state.discovery_transport = FakeBoards().transport()`.

## Job matching (M7) in brief
`services/matching/`: `signals.py` (posting patterns, skill detection), `rules.py`
(`Candidate` facts, eligibility, rules score, `RULES_VERSION`: bump it when logic changes),
`ai.py` (facts, request, schema, `ground`, `blend`), `service.py` (`refresh`, `ensure_match`,
`ai_score`, state). `job_matches` is per user; `discovery.list_jobs` outer-joins it with the
user id in the join condition. The frontend calls `POST /api/matches/refresh` before listing.

## Application automation (M8) in brief

- `services/applications/` contains the private draft and history service, the Playwright
  runner and the local preview form. The API is under `/api/applications`.
- Job visibility is checked when a draft is first created. Draft creation is unique per
  user and job. A dry-run request UUID deduplicates retries for each application.
- The runner opens only a trusted in-memory form in a fresh context. It fills confirmed
  profile details, attaches the owner's default résumé and stops at the local review
  screen. The latest screenshot is private and can contain profile details.
- After pulling the milestone install the Python dependency using `pip install -e ".[dev]"`,
  run `python -m playwright install --only-shell chromium`, then `alembic upgrade head`
  from the backend virtual environment.

## Answers and clarifications (M9) in brief

- `services/clarifications/` owns inbox items and approval. The frontend adds questions
  from an application detail and can filter the inbox to that draft.
- `grounding.py` retrieves owner-scoped excerpts and uses the existing AI router to
  select passage IDs. The server verifies the IDs and assembles a suggestion from the
  source text. Sensitive questions stay in manual review.
- Approval stores the answer snapshot and cites unchanged source passages. Reusable
  answers and their first version are created in the approval transaction.
- The preview pauses while any question is pending. The final resolution records
  `ready_to_resume`. The next dry run fills approved answers into the trusted local form.
- Configure one provider under **AI Providers**, add a synthetic note, then choose
  **Draft from notes** for a matching question to check a live connection.

## Vault, email and portal practice (M10–M12)

- `services/credentials/` handles wrapped per-user keys and career logins. On Windows,
  install the updated backend dependencies to access Credential Manager. Vault writes,
  reveal and removal use `RecentAuthDep`. Reads are masked and audit data contains no secrets.
- `services/email/` handles OAuth with encrypted, session-bound state and refreshable tokens.
  Follow [EMAIL_SETUP.md](EMAIL_SETUP.md) for Gmail or Outlook consent on the local app.
  The provider registrations were not configured on the development machine.
- `services/authentication/` drives the in-memory practice portal and mailbox. The
  browser only permits trusted fixture requests. Encrypted session state is scoped to
  owner and domain. The simulated remote account lives in memory and resets on restart.
- Apply migrations through `1dc5c0bb5059` after pulling the batch.

## Credential transfer (M13) in brief
- `services/credentials/backup.py` (scrypt + AES-GCM `.jabackup`), `formats.py` (parsers and
  CSV writers, size and item caps), `transfer.py` (export, preview, import with dedup by
  username digest). Routes sit under `/api/credentials/export/*` and `/import*`, all
  `RecentAuthDep`. Import is stateless: the file is uploaded again on confirm (D27).

## Background automation (M14) in brief
- `services/automation/queue.py` is the Postgres queue (D3). `tasks.py` holds the handlers
  and `HANDLERS`, `service.py` holds settings, `tick` (scheduler), status and heartbeats.
  `app/worker.py` is the process. Add a task kind by writing a handler that takes
  `(ctx, db, task)`, returns ids/counts, raises `TaskError(msg, retry=)`, and registering it.
- Run it with `.\.venv\Scripts\python -m app.worker` from `backend` (`--once` drains the
  queue and exits). Leases default to 15 minutes (`WORKER_LEASE_SECONDS`).
- Tests drive `run_pending(ctx, sessionmaker)` with a `WorkerContext` whose discovery
  transport is mocked; see `tests/test_automation.py::ctx_for`.
- Redis is still unused (D3).

## Reports (M15) in brief
- `services/reports/content.py` (allow-listed builder and plain-text rendering),
  `mailer.py` (stdlib SMTP, TLS required for remote hosts), `service.py` (settings, `tick`
  for daily reports and hourly-limited alerts, generate, deliver, preview). Report tasks
  `daily_report` and `urgent_alert` run through the automation queue but ignore the
  per-user automation pause (`queue.NOTIFY_KINDS`).
- Anything added to a report must come through `content.py` and be safe to email (D29).
- Apply migrations through `e34c190c9da8` after pulling the batch.

## Recruitment mail (M16) in brief
- `services/recruitment/`:
  - `mail.py`: Gmail and Graph reads on fixed hosts, plain-text bodies, caps;
  - `classify.py`: rules, deadlines, scam flags, matching; add patterns here, with a test;
  - `service.py`: sync, store, link, outcome updates, inbox, deadlines, `tick`.
- `connections.access_token()` refreshes tokens for background reads. The worker needs
  `WorkerContext.vault` (built in `app/worker.py`).
- Tests use a fake mail server (`tests/test_recruitment.py::FakeMail`) and
  `install_mailbox(app)`.

## Modes, submission and hardening (M17) in brief
- **Modes:** `automation_settings.operating_mode`, capped by `MAX_OPERATING_MODE` through
  `automation.service.effective_mode`. `PUT /api/automation/mode` uses `RecentAuthDep`.
- **Submission:** `applications.service.submit()` uses `browser.run_submission` and
  `preview.practice_submission` to drive the practice form only. Review submits through
  `POST /api/applications/{id}/submit`; Autonomous submits inside the `prepare_draft` task.
- **Hardening:** `core/ratelimit.py` holds the per-IP limits; security headers live in
  `main.py`; account deletion is `services/auth/account_deletion.py`.
- **Route sweep:** `tests/test_production.py` walks the OpenAPI schema. Add genuinely
  public routes to `PUBLIC` there.
- **Migrations:** apply through `b8849774ae8f` (AI daily budget) after pulling.
- **AI sign-in (D36):** `services/ai/login.py` (CLI sign-in launcher), `providers/cli.find_bundled`,
  `POST /api/ai/providers/{kind}/connect`, and the daily budget check in `router.run`.
- **Post-M17 additions:**
  - Jobright lists: `discovery/sources/jobright.py`.
  - Posted-pay parsing: `matching/pay.py`. The minimum-pay check is in `rules.eligibility`.
  - Tailored salary answers: `clarifications/salary.py`.
  - Résumé experience and projects: `documents/entries.py`, with
    `POST /api/documents/{id}/extract` to read a file again.

## Live job discovery

- The Jobs page starts with a rolling 24-hour window, verified dates and newest first.
  The board directory is in `frontend/src/components/jobs/sources-panel.tsx`.
- A visible Jobs page checks `POST /api/jobs/live` every minute for up to three enabled
  followed boards due for a scan. The Jobs list reloads every 30 seconds and immediately
  after incoming board results. The browser pauses these requests while the tab is hidden.
- The worker continues scheduled discovery when the page is closed. Both use the same
  ten-minute board cooldown and PostgreSQL advisory lock. Board feeds can lag publication.

## Automation readiness and live integration

- Start the worker from backend with `.\.venv\Scripts\python -m app.worker`. Overview shows
  the latest worker heartbeat and links to Automation, AI Providers and Email Connections.
- Automated drafts use the last 24 hours of verified posting dates and the user's job
  preferences. Untimestamped jobs remain available in manual discovery.
- Greenhouse is the first candidate for live integration. Identify an employer-authorized
  board or sandbox and obtain its Job Board API credentials before enabling live sends.
  The unfinished ATS prototype is separate from the practice submit flow.

## Beyond the roadmap (needs the owner's decision)
1. **Employer submission:** a real ATS adapter (Greenhouse/Lever/Ashby). Needs the owner's
   explicit authorization, each portal's terms, and per-portal tests (D31).
2. **Account recovery:** password reset and email verification for JobApplier accounts,
   now that SMTP exists.
3. **File encryption:** encrypt uploaded files at rest with per-user vault keys.
4. **Hosted pieces:** a shared rate-limit store and a KMS, if a hosted deployment is wanted.
