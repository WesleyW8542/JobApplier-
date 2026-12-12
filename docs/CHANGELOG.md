# Changelog

## [Unreleased]

- Track each application through explicit states with every change made in one place. Submit is never pressed twice: a run that stops after pressing it, or a crash, leaves an "Unconfirmed submission" the user resolves (or a confirmation email does). Postings listed by several job lists, or one requisition under several locations, get one application. Submissions keep their confirmation evidence.

- Screen internships on their full postings: fetch each shortlisted posting from the employer's job system, reject roles with requirements the user can't meet (PhD or master's only, graduation window, experience, major, season, full-time, country, closed), score relevance 0–100 with configurable apply and review thresholds, and show the score and the posting's own words on each job.

- Attach the default transcript to application forms that ask for one, and show Résumé and Transcript slots on the Documents page. A required transcript that isn't uploaded stops the preview with a link to Documents.

- Auto-apply now checks for new postings every 10 minutes instead of every hour. The check interval is stored in minutes (at least 10, matching the per-source download cooldown).

- Check hardware-leaning internship titles for software relevance even when they match a title keyword, with a stricter rules fallback, so electrical or hardware roles aren't applied to.

- Add a "Not for me" button to unsent applications: it removes the application, cancels its queued work and dismisses the job so automation won't prepare it again.

- Wait for single-page sign-ins (such as Oracle's email-only page) to show the form or a code prompt instead of reloading too early. Remove the manual "Add an application question" box from application details.

- Simplify the Automation page around one Auto-apply switch, a two-choice sending mode and the application list. Limits, instructions and the activity log move under More settings.

- Check internships outside the user's title keywords for software relevance (AI first, rules when no AI is available) and apply to the relevant ones.

- Apply on employers' own career sites and live Workday: create accounts with one shared, vault-stored password, finish email verification from Gmail, and fill multi-page forms. Other sites wait for the user's Submit even in Autonomous mode.

- Prepare applications for every eligible role matching the user's title keywords instead of requiring a minimum match score.

- Show which application automation is filling or sending, and each recent application's status, on the Automation page. Hide the practice portal when employer submission is on.

- Approve reviewed applications without re-entering your password. Choosing Review or Autonomous mode still asks for it.

- Fill live Greenhouse, Lever and Ashby forms when employer submission is enabled. Restrict live preview and submission network traffic.

- Show employer previews and require an explicit live opt-in for Autonomous submissions.

- Start application automation from one button and save instructions for AI-drafted answers.

- Schedule application summaries every few hours from the Reports page.

- Keep Autonomous submissions within the shared daily limit and recheck mode before sending.

- Show an in-app approval alert for ready application previews in Review mode.

- Fix password confirmation when saving Review mode.

- Simplify workspace navigation and group setup tools on a Settings page.

- Draft open-ended answers from confirmed résumé experience and the employer’s job posting.

- Guide users through Gmail setup with the exact callback URL and a configuration recheck.

- Offer Gmail for new mailbox connections. Preserve access to disconnect existing Outlook mailboxes.

- List recent applications in daily reports and alert users when a draft needs review.

- Fix a database lock that could stall Claude and ChatGPT sign-in checks.

- Show representative intern roles next to each GitHub tracker's Follow button.

- Recommend GitHub internship trackers by track and merge followed tracker results with
  direct employer boards in Jobs. Add Astranis, IMC Trading, and Nuro to the board directory.
- Show internships first seen in the past 24 hours and keep employer-verified publication
  dates available as a separate filter.

- Find and follow eight verified tech-company boards from a searchable directory.
- Open Jobs to a list of verified postings from the last 24 hours, newest first. The
  visible list refreshes every 30 seconds and the page periodically checks due boards.
- Share board-check cooldowns across users, including after failed checks. Concurrent
  scans of the same board reuse its results.

- Show the worker heartbeat and the signed-in user's AI and mailbox configuration on Overview.
- Restrict automatically prepared applications to eligible jobs with verified posting dates
  within the past 24 hours. Recheck freshness and preferences as queued work runs.
- Look up publication dates using the Greenhouse job detail API for recently edited listings.
- Honor the emergency pause when submitting from a reviewed practice preview.

- **Simpler AI Providers page:** "Log in with Claude" / "Log in with ChatGPT" connect your
  plan through the official Claude Code or Codex sign-in, found automatically even when
  only an editor extension installed it. A slider sets how much AI the app may use each
  day (a share of 200 requests). API keys, local models and fallback moved under Advanced.

- **Fixed:** the AI Providers page could show "Server error" on its first visit. Two
  simultaneous first loads both tried to create your AI settings.

- **Locations dropdown:** the Locations preference is now a dropdown with quick picks
  ("California + New York", major tech hubs), every US state, and a custom city option. A
  state matches all its cities by name or postal code: California matches
  "San Francisco, CA". "CA" no longer matches "Chicago".
- **Minimum pay:** set a minimum hourly pay on your profile. Jobs whose posted pay is below
  it are marked ineligible. Jobs that don't post pay still show.
- **Salary questions:** "What are your salary expectations?" is pre-filled from that role's
  posted pay, never below your minimum, for you to approve. Questions about current or
  past pay still wait for you.
- **Résumé upload:**
  - It now suggests work experience (company, title, location, dates, bullet points),
    projects (name, link, technologies) and your location, alongside the existing contact
    details, skills and education.
  - **Fill profile from this** re-reads a résumé you've already uploaded.

## 1.0.0 — Milestone 17: Production readiness

- Review and Autonomous modes: submit reviewed applications yourself, or let automation
  submit clean, eligible drafts within a daily limit. Submissions only reach the local
  practice portal; nothing is sent to an employer.
- The header shows your current mode. Changing it asks for your password; Autonomous also
  needs the server owner's permission (`MAX_OPERATING_MODE`).
- Delete your account and all of its data from the Profile page.
- Per-network limits on sign-in and registration, standard security headers, and a test
  that every private API route requires sign-in.
- Deployment guide (docs/DEPLOYMENT.md) and a security review with known gaps.
- Follow Jobright's public internship lists on GitHub (e.g. 2026-Software-Engineer-Internship),
  with remote, hybrid and on-site details.

## 0.16.0 — Milestone 16: Recruitment email monitoring

- Recruitment Inbox: confirmations, assessments, interviews, offers and rejections from
  the mailboxes you choose to track, with time-sensitive mail first.
- Deadlines extracted from messages, and possible scams flagged (payment requests, requests
  for sensitive data, chat-app interviews).
- Messages linked to your applications update their hiring status; you can correct any
  label or link.
- Hourly checks by the worker, a recruitment section in daily reports, and urgent alerts
  for interviews, assessments and offers.

## 0.15.0 — Milestone 15: Daily reports and alerts

- A daily report at your chosen hour and time zone: new jobs and recommended matches,
  drafts to review, questions waiting for you, AI usage (requests, tokens, paid API calls,
  reported cost) and automation results.
- Urgent alerts when an application question needs your answer, at most once an hour.
- Reports page with history, a "preview today" button and delivery settings.
- Optional email delivery through your own SMTP server (env vars); reports always stay in
  the app. Reports never include passwords, saved logins, your answers or question text.

## 0.14.0 — Milestone 14: Background automation

- A background worker (`python -m app.worker`) runs discovery, matching, AI scoring and draft
  preparation on a schedule, from a durable Postgres task queue with retries and crash recovery.
- Automation page: turn it on, choose what it does and set daily limits; see worker status
  and task history; run it now.
- One-click emergency pause per account, plus `AUTOMATION_PAUSED` to stop every worker.
- Drafts stop at the local preview. Nothing is ever submitted automatically.

## 0.13.0 — Milestone 13: Credential export and import

- Download an encrypted backup of your saved logins, protected by a passphrase you choose.
- Export a Bitwarden or generic CSV for your password manager, with a clear warning first.
- Import JobApplier backups, Bitwarden (CSV or unencrypted JSON), 1Password (.1pux or CSV)
  and browser CSVs; preview what's new, duplicate or unusable, then pick what to import.
- Every export and import asks for your password again and appears in Vault activity.

## 0.12.0 — Milestone 12: Portal registration and login

- Practice explicit account creation, registration email checks and saved-credential sign-in.
- Reuse an encrypted, expiring browser session for the same user and portal.
- Pause on CAPTCHA, MFA, rate limits, rejected logins and ambiguous verification messages.

## 0.11.0 — Milestone 11: Email connections

- Connect Gmail and Outlook through read-only OAuth.
- Encrypt and refresh provider tokens through the credential vault.
- Check or disconnect mailboxes from Email Connections.

## 0.10.0 — Milestone 10: Credential vault

- Save, edit, reveal and remove career portal logins in Accounts & Credentials.
- Generate unique passwords with the operating system's cryptographic random source.
- Wrap per-user vault keys with Windows Credential Manager, require recent authentication for
  sensitive actions, and record actions in a private audit log.

## 0.9.0 — Milestone 9: Answers and clarifications

### Added

- Add questions to an application draft and approve, edit or skip them in Clarifications.
- Request a draft made from cited passages in your knowledge base and answer library.
- Save approved reusable answers to the library and resume the local preview after review.

### Security

- Sensitive questions stay in manual review, and their answers are scoped to the application.
- The AI receives bounded excerpts only when you request a draft. The server constructs the
  suggestion from verified passages, and filling requires explicit approval.

## 0.8.0 — Milestone 8: Application automation

### Added

- Prepare an application from Jobs and track its dry-run history in Applications.
- Fill a local multi-step form from the candidate profile and attach the default résumé.
- Review required fields and the latest screenshot. Chromium tests cover synthetic ATS forms.

### Security

- The browser only loads an in-memory preview. Form submissions and outbound page requests
  are blocked. Drafts, events and screenshots are scoped to the session user.

## 0.7.0 — Milestone 7: Job matching
### Added
- Eligibility checks for every job: sponsorship, U.S. citizenship, clearance, PhD, graduation
  year, excluded title words and closed listings, using only answers you gave.
- Rules-based match score (skills, role, location, job type) with a breakdown, matched and
  missing skills, and a flag when a posting has too little detail to judge.
- Optional AI assessment through your AI provider: summary, strengths citing your own profile
  facts, gaps, and a recommendation; score this job or a whole page.
- Sort by best match, "Recommended" filter with a threshold in preferences, save and hide.
### Security
- AI never receives your name, contact details, links, or work-authorization and
  sponsorship answers; claims the AI can't back with your facts are removed.

## 0.6.0 — Milestone 6: Job discovery
### Added
- Follow public job boards: Greenhouse, Lever and Ashby company boards, and SimplifyJobs
  internship lists on GitHub. Add by careers-page link or board name; check one or all now.
- Shared, deduplicated job store: the same posting from several boards is one job; jobs no
  longer listed are marked closed and reopen if they return.
- Job Discovery page: search, posted-within, job type, remote, verified-date and
  preference filters; honest posting-date labels; detail drawer with plain-text description
  and links to the original posting.
- Simple job preferences (title keywords, exclusions, locations, remote, types, max age).
### Security
- Only fixed, documented public API hosts are contacted; no user-supplied URL is fetched,
  no redirects are followed, responses are size-capped; job text is never rendered as HTML.

## 0.5.0 — Milestone 5: AI providers
### Added
- Interchangeable AI providers behind one contract: Claude Code and Codex CLIs (your own plan),
  Anthropic, OpenAI and Gemini APIs (your own key), and local Ollama models.
- Provider router with user-defined order, consent-based fallback, retries, output validation,
  daily request and monthly token limits, and usage and provider-switch history.
- AI Providers page with connection checks, model lists, a test request and usage display.
- Password re-confirmation dialog for sensitive changes.
### Security
- API keys encrypted at rest (AES-256-GCM, bound to the owner), write-only, never logged.
- CLI providers run sandboxed: empty working folder, no API keys or app secrets in their
  environment, prompt over stdin, no tools.
- Untrusted text is fenced in prompts; switching from a plan to a paid API needs explicit consent.

## 0.4.0 — Milestone 4: Knowledge base
### Added
- Markdown knowledge base with folders, editor and live preview.
- Import of zipped folders and Obsidian vaults; starter templates; synthetic example vault.
- Retrieval v1: heading-based chunks searched with Postgres full-text search, with sources.
- Answer library with categories, company-specific scope, version history and suggestions.
- MIT license.
### Security
- Zip import guards (size checked before reading, `.md` only, no overwrites); search queries
  reduced to plain tokens; markdown preview renders no raw HTML or remote images.

## 0.3.0 — Milestone 3: Documents (`b01fe55`)
### Added
- Document upload (PDF, DOCX) with content-based validation, size cap, duplicate detection.
- Text extraction (pypdf, python-docx) and deterministic profile suggestions with source lines.
- Review-and-apply flow that merges approved suggestions into the profile.
- Documents page: drag-and-drop upload, open, rename, default per type, replace, delete.
### Security
- Rejects macro-enabled, password-protected, zip-bomb and disguised files; files stored under
  server-generated names; downloads send `nosniff` and `no-store`.

## 0.2.0 — Milestone 2: Authentication & candidate profiles (`ee86d47`)
### Added
- PostgreSQL persistence with SQLAlchemy 2 and Alembic migrations.
- Account registration, login, logout and re-authentication with argon2id and server-side sessions.
- Login lockout, timing-equalized login, Origin-based CSRF protection.
- Candidate profile API and editor (contact, work eligibility, education, experience, projects, skills, preferences).
- Login and register pages, auth-gated dashboard, user menu.
- Cross-user isolation test suite.
### Changed
- Frontend calls the backend same-origin through a Next.js `/api` rewrite (`BACKEND_URL`).
- Local service URLs use 127.0.0.1 (fixes a 2 s IPv6 fallback per DB connection on Windows).
- System status reports live database health.

## 0.1.0 — Milestone 1: Project foundation (`af0b799`)
### Added
- FastAPI backend skeleton with health and system-info endpoints, request IDs, redacted JSON logging.
- Provider-agnostic contracts for AI providers, job sources (with dedup fingerprinting) and email providers.
- Next.js 16 + Tailwind 4 frontend shell with navigation for all planned sections and a live system status panel.
- Docker Compose for PostgreSQL (pgvector) and Redis.
- Project documentation and agent entry points (CLAUDE.md, AGENTS.md).
