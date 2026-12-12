# Progress

**Current milestone:** 20, Application state machine: complete, awaiting owner review.
Phase 2 (M18–M27, the autonomous internship agent) is planned in ROADMAP.md; findings are
in AUDIT.md.
**Next:** 21, Browser automation overhaul.

## Application state machine (M20)

- `applications/states.py` holds the statuses, the allowed transitions and `move`, the only
  code that changes a status; each change is recorded as an event. `stage` maps statuses to
  the pipeline stages shown to users.
- Submission commits `filling` before the browser opens and `confirming` just before Submit
  is pressed (compare-and-set). A retried task finding `confirming` makes it
  `submission_unverified`; nothing re-sends it. The user resolves it, or a confirmation
  email received after the press does.
- `posting_key` blocks a second application to the same posting from another job row.
- Limits: opening, sign-in and validation happen inside one browser run, so they show as
  "Filling the form" rather than separate states; a duplicate job still uses one draft task
  (it ends as "duplicate"); different requisitions for the same role and company stay
  separate applications.

## Eligibility screening (M19)

- `services/screening`: posting fetcher (public ATS JSON and schema.org), requirement
  reader with excerpts, 0–100 relevance score, and the per-check screening pass.
- Mandatory failures live in `matching.rules.eligibility`; drafting needs eligible plus the
  apply band. Settings are in Job preferences → Screening for auto-apply.
- Limits: requirements are read by patterns, so unusual wording can slip through (AI only
  re-scores relevance, not eligibility); Workday rate-limits bursts, so its postings arrive
  over several checks; postings without a verified date are never auto-applied to.

## Live employer submissions

- Review displays filled answers from the employer form and requests destination-specific confirmation.
- Live Autonomous sending requires a fresh password-confirmed opt-in and a matching form preview.


## Starting applications

- Start applying starts discovery and draft preparation in an already approved operating mode.
- Saved instructions guide AI answers using the candidate's grounded evidence.


## Scheduled application summaries

- Reports supports summaries every few hours, with submitted roles and companies for each interval.
- A delayed worker rolls overdue intervals into one report covering the missed time.


## Autonomous submissions

- Enabling automation in Autonomous mode selects draft preparation.
- The worker rechecks the current mode before submission and shares the daily cap across workers.


## Automation review alerts

- Draft preparation is selected when enabling scheduled automation in Review mode.
- A header alert links to a ready application that still needs manual approval.


## Review mode

- Fixed password confirmation during a mode change and kept the save message visible after refresh.


## Workspace navigation

- Simplified the desktop and mobile navigation and removed empty Overview metrics.
- Grouped setup and diagnostics under Settings and linked résumé uploads from Profile.


## Open-ended application answers

- Draft answers from confirmed résumé experience and projects, with notes as supplementary evidence.
- Company-interest answers connect an employer-posting detail to the candidate's experience
  and show the supporting excerpts for review.


## Application email updates

- Email Connections guides Gmail setup and lets users recheck OAuth configuration after a restart.
- Email Connections offers Gmail for new connections. Existing Outlook mailboxes can be disconnected.
- Daily reports list recent submissions by role and company and identify practice submissions.
- Urgent alerts include applications waiting for review and link to the Applications page.
  Outgoing email uses the configured SMTP service and the user's Reports preferences.


## AI sign-in

- Provider checks release database locks before contacting the local CLI. The setup screen
  now reports check failures and allows a retry.


## Internship tracker discovery

- Jobs filters internships by track using feed categories and role titles. Sources recommends
  relevant GitHub feeds from Simplify / Pitt CSC, Jobright, and Internship Radar, with
  representative roles shown next to each Follow button.
- Internship Radar imports open internships sourced from employer boards. The direct-board
  directory also includes Astranis, IMC Trading, and Nuro.
- The internship feed defaults to the past 24 hours by first discovery. Verified publication
  dates are separately filterable for sources that publish them.
- Public feeds can delay publication and omit roles. The first discovery time reflects when
  JobApplier imported the listing.


## Live job discovery

- Verified eight public Greenhouse and Ashby boards and added a searchable follow directory.
- Jobs starts with a verified, newest-first feed from the last 24 hours. The active page
  refreshes automatically and checks due followed boards with a shared cooldown.
- Recent verified postings appear as the public provider publishes them. Older and
  undated listings are accessible through the Jobs date filters.

## Automation readiness

Overview shows the real task queue and account configuration. Scheduled drafting applies
the user's preferences and requires a verified posting within 24 hours. Employer
submission is pending an authorized Greenhouse target.

## Done
### Milestone 1: Foundation (commit `af0b799`)
FastAPI and Next.js skeletons, redacted JSON logging, core contracts (AI, job sources, email),
docs, Docker Compose.

### Milestone 2: Auth & profiles (commit `ee86d47`)
- SQLAlchemy 2 models + Alembic migration: `users`, `sessions`, `candidate_profiles`,
  `education`, `experiences`, `projects` (all private tables: `user_id` FK, index, cascade)
- Auth API: register, login (lockout + timing equalization), logout (server-side revocation),
  `me`, re-auth for sensitive operations; httpOnly session cookie; Origin-based CSRF check
- Profile API (`GET`/`PUT /api/profile`), session-scoped, with validation (URLs http(s) only,
  YYYY-MM dates, bounded lists, blank → "not answered")
- Frontend: login and register pages, auth gate (`proxy.ts` + `AuthProvider`), user menu and sign
  out, full Candidate Profile editor; `/api` rewritten same-origin to FastAPI
- System status now reports real database health

### Milestone 3: Documents (commit `b01fe55`)
- `documents` table + migration; local file storage (`storage/<user_id>/`, gitignored)
- Upload API with content-based type detection (PDF and DOCX), 10 MB cap, macro, encryption and
  zip-bomb rejection, per-user duplicate detection, filename sanitization
- Text extraction (pypdf, python-docx) and deterministic suggestions with source lines:
  name, email, phone, LinkedIn, GitHub, website, skills (curated dictionary), education, GPA
- Review flow: approve or edit each suggestion → merged into the profile without overwriting
- Documents page: drag-and-drop upload, list, open, rename, default per type, replace, delete

### Milestone 4: Knowledge base (commit `7685431`)
- `knowledge_files`, `knowledge_chunks`, `answers`, `answer_versions` + migration
- Markdown file CRUD with folder-style paths; files re-chunked by heading on every save
- Import a zipped folder or Obsidian vault (.md only, `.obsidian/` skipped, never overwrites);
  starter templates; synthetic example vault in `examples/knowledge-base/`
- Retrieval v1 (D17): Postgres full-text search, ranked chunks with file + heading source and
  highlighted snippets (`GET /api/knowledge/search`)
- Answer library: categories, company-specific answers, append-only versions with restore,
  `GET /api/answers/suggest` that never offers another company's answers
- Knowledge Base page: file tree, markdown editor with live preview, import, templates,
  search tab, answer library tab with reuse tester

### Milestone 5: AI providers (commit `db8c270`)
- Adapters: Claude Code CLI, Codex CLI (user's own plan, sandboxed), Anthropic, OpenAI and
  Gemini APIs (official SDKs, user's own key), Ollama local models; fake provider for tests
- Router: user-ordered providers, consent-gated fallback (plan → paid API needs a second
  opt-in), one retry for invalid output/timeouts, schema re-validation, daily request and
  monthly token limits, usage and switch records
- API keys encrypted (AES-256-GCM, bound to user) and write-only behind password re-check
- AI Providers page: order, enable, models (from the connection check), keys, limits,
  fallback consent, a test request, usage and switch history; reusable re-auth dialog

### Milestone 6: Job discovery (commit `73681f5`)
- `jobs` + `job_source_refs` (shared public data), `job_sources` + `job_preferences` (per user)
- Adapters: Greenhouse, Lever, Ashby public APIs and SimplifyJobs GitHub lists, on fixed hosts
  (Jobright's public GitHub lists added after M17)
  with bounded fetches; HTML to plain text; employment type and remote detection
- Upsert with cross-source dedup, close/reopen on delisting, 10-minute shared cooldown
- `/api/jobs` (list with filters and paging, detail), sources CRUD + fetch, preferences
- Job Discovery page: jobs, boards you follow, preferences

### Milestone 7: Job matching (commit `9564dd4`)
- `job_matches` (per user) + `job_preferences.min_score`
- Eligibility checks from posting patterns vs. explicit profile answers (unanswered = review)
- Rules score with breakdown and limited-evidence handling; incremental refresh by input hash
- On-demand AI assessment (`evaluate_job_match`) with minimal facts, citation grounding,
  70/30 blend and staleness tracking; `/api/matches` (refresh, detail, ai-score, state)
- Jobs page: score badges, best-match sort, Recommended/Saved filters, save/hide, match
  panel in the job drawer, score-this-page with AI

### Milestone 8: Application automation (commit `a3eae5a`)
- Create a private, idempotent draft from a job and review its dry-run status and history.
- A Playwright dry run fills known profile fields and attaches the default résumé to a
  local multi-step preview. Missing required fields are shown for review.
- The latest screenshot is owner-only. The runner uses an in-memory preview and blocks
  page requests to other destinations. Tests cover synthetic Greenhouse-, Lever- and
  Ashby-style forms, duplicate requests, failure recovery and user isolation.

### Milestone 9: Answers and clarifications (commit `9b5326d`)

- Add a question to a local application draft and review it in the Clarifications inbox.
- On request, the AI provider selects and orders passages retrieved from the user's notes
  and answer library. The server validates the selections and shows the source of each passage.
- Sensitive questions and insufficient evidence stay pending for manual review. Approved
  reusable answers are saved to the answer library, scoped by company by default.
- The application pauses with unresolved questions and can resume a local Playwright dry run
  after they are approved or skipped. The preview fills only approved answers.

### Milestone 10: Credential vault

- Encrypted career accounts use per-user keys wrapped by a master key in Windows Credential Manager.
- Accounts & Credentials supports manual logins, password generation, editing, reveal and removal.
- A recent password check gates sensitive actions. Private audit records persist after local
  credential removal.

### Milestone 11: Email connections

- Read-only Gmail and Outlook OAuth with PKCE and single-use state bound to the initiating session.
- Vault-encrypted tokens, connection checks, refresh, reconnect and disconnect.
- Provider setup documented in [EMAIL_SETUP.md](EMAIL_SETUP.md). Automated verification uses
  mock OAuth endpoints and synthetic mailbox identities.

### Milestone 12: Portal registration and login

- Run synthetic portal registration, email verification, and sign-in from Accounts & Credentials.
- Require separate authorization to create a practice account. Pause on CAPTCHA, MFA, rate
  limits, invalid credentials and missing or ambiguous verification messages.
- Persist encrypted, expiring Playwright state by user and login domain. A valid session is
  reused before opening credentials from the vault.

### Milestone 13: Credential export and import
- Passphrase-encrypted `.jabackup` export and restore (scrypt + AES-256-GCM)
- Bitwarden and generic CSV export behind an explicit plaintext acknowledgement
- Import from JobApplier backups, Bitwarden CSV/JSON, 1Password 1PUX/CSV and browser CSV with
  a masked preview, duplicate detection and selective, all-or-nothing import
- Backup and transfer panel on Accounts & Credentials; per-account audit of every transfer

### Milestone 14: Background automation
- `automation_settings`, `task_runs` and `worker_heartbeats` tables; a Postgres queue with
  `SKIP LOCKED` claims, leases, exponential backoff, idempotency keys and crash recovery (D3)
- Worker process `python -m app.worker` (`--once` for a single pass): heartbeat, recovery,
  scheduler tick and task loop; logs ids only
- Tasks: discover (followed sources), match (refresh, then queue AI scores and drafts within
  daily caps), AI score (through the router and its consent rules), prepare draft (local
  preview only)
- Automation page: emergency pause/resume, worker status, settings, run now, task history (D28)

### Milestone 15: Daily reports and alerts
- `notification_settings` and `reports` tables; daily reports at a local hour (DST-aware) and
  urgent question alerts (at most hourly) scheduled by the worker through the same queue
- Allow-listed, plain-text report content: jobs, applications, pending questions (company and
  title only), AI usage, automation outcomes (D29)
- In-app outbox with read state and preview; optional SMTP delivery to the account's own
  address with TLS required and retries on failure
- Reports & Activity page: delivery settings, history and report viewer

### Milestone 16: Recruitment email monitoring
- Opt-in tracking per mailbox. Reads go through the official Gmail/Graph APIs with the
  read-only token: keyword-scoped on Gmail, filtered locally on Graph, at most 50 messages
  per sync.
- Rule-based categories, deadline extraction, scam flags and conservative application
  matching (D30). Bodies are never stored.
- `recruitment_messages` table, application `recruitment_status`, hourly `email_sync`
  worker task.
- Recruitment Inbox page with corrections and deadlines; recruitment sections in daily
  reports and urgent alerts.

### Milestone 17: Production readiness
- Per-user Dry run / Review / Autonomous modes with a server ceiling and password checks.
  Submission goes to the practice portal only, idempotent and capped per day (D31).
- Per-IP rate limits, security headers, account deletion, and a route-level authentication
  sweep (D32).
- Deployment guide, security review with known gaps, final README.

## Test status
Backend: 381 passing (M13: 11 + 1 isolation; M14: 14 + 1; M15: 12 + 1; M16: 19 + 1; M17: 12; post-M17 Jobright, pay, résumé entries, locations and AI sign-in: 56) against `jobapplier_test` using the real Alembic migrations. Ruff is clean.
The Windows Credential Manager probe used a temporary synthetic entry. Gmail and Outlook OAuth
were tested against mocks. Chromium verified synthetic registration, email verification, login,
challenge pauses, encrypted session reuse, and isolation. A browser walkthrough through
Next.js and FastAPI covered vault creation and reveal, practice registration and reuse,
and mocked Gmail consent through the callback.
Chromium verified the M8 and M9 workflows through Next.js and FastAPI with synthetic data,
including adding a question, drafting, reviewing citations, approving and resuming a preview.
One live Codex CLI test selected the expected synthetic passage. Frontend lint, typecheck and build
passing. End-to-end auth and profile flow verified through the Next.js proxy (M2), and
document upload, extract, apply and download against a live backend (M3), and vault import,
search and answer suggestions against a live backend with the example vault (M4), and AI
provider setup, checks, test request and key handling against a live backend (M5; no real
AI calls at that milestone), and following and fetching
real public boards (Greenhouse, Lever, Ashby, Simplify list) against a live backend (M6), and
match refresh, sorting, filters and state against 4,157 real postings (M7; AI scoring verified
with a fake provider only at that milestone).

## Known issues / limitations
- Recruitment classification is rule-based and English-only. Unusual wording is missed or
  mislabelled, so labels can be corrected in the inbox. Graph reads up to 50 recent
  messages per sync before filtering.
- Uploaded files aren't encrypted at rest. There's no password reset for JobApplier
  accounts (see SECURITY.md, Known gaps).
- Browser filling and portal sign-in use local practice forms. Live ATS adapters are pending.
- Gmail and Outlook require separate OAuth app registrations before a live mailbox check.
- The latest preview screenshot can contain profile details and the résumé filename.
  It is kept in the application row, with the same at-rest protection as the profile.
- No password reset or email verification for our own accounts yet. SMTP sending exists since M15,
  but the account flows aren't built.
- Lockout is per account, plus in-memory per-IP limits (single process).
- Review and Autonomous modes submit only to the local practice portal. No employer ATS
  adapter exists, and adding one needs the owner's explicit authorization (D31).
- The worker must be started by hand (`python -m app.worker`); there is no Windows service or
  tray launcher yet. Reports and automation only run while it is running.
- Email reports need your own SMTP settings; Gmail/Outlook OAuth is read-only and isn't used
  to send. Without SMTP, reports stay in the app.
- Daily caps count tasks created since midnight UTC, not in the user's time zone.
- Eligibility patterns are English-only and conservative: unusual phrasing can be missed, so
  the posting itself remains the authority. Clearances aren't tracked at all.
- List-only sources (Simplify, Jobright) have no descriptions, so their scores rest on title, type and
  location; the UI flags these as limited evidence.
- First match refresh for a large list takes ~1.5 s in the request; later refreshes only
  recompute changes. AI scoring is one request per job, started by the user.
- Extraction is heuristic: experience and projects aren't extracted yet (M5 AI); scanned PDFs have
  no OCR; "University, City" without a state keeps the city in the school name.
- Vault encryption covers career credentials, mailbox tokens and portal browser state.
  Uploaded files are still stored directly on disk. Parsing runs inside the request.
- Retrieval is keyword-based: synonyms don't match and single-letter terms ("C") are ignored;
  embeddings come later (D17). Knowledge notes are stored unencrypted, like the profile.
- Application questions are added by the user in the local preview workflow.
  The AI can select and order source passages. The user can edit the answer before approval.
- AI adapters are verified against mocks and a fake CLI, not live services: run a test request
  with your own provider to confirm. Plan usage for Claude Code/Codex isn't reported.
- Manual AI calls still run inside the HTTP request; background scoring uses the queue (M14).
- Board fetches run in the request and only on demand; scheduled discovery comes in M14.
- Dedup misses when a board slug glues a legal suffix onto the name ("examplecorp" vs
  "Example Corp"). Lever and Ashby don't return company display names, so the board name is
  shown. Simplify listings have no description (open the posting). Jobs nobody follows any
  more stay in the shared table (pruning later).
