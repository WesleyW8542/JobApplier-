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

### D14 — pypdf instead of PyMuPDF for PDF text — Accepted (M3)
PyMuPDF is dual-licensed **AGPL-3.0 or a paid Artifex commercial license** (verified from its wheel
metadata). AGPL would oblige anyone hosting this app publicly to publish the full source under
AGPL. `pypdf` (BSD-3) and `python-docx` (MIT) carry no such obligation. Trade-off: pypdf's
text extraction is less faithful on complex multi-column layouts and has no OCR. Parsing sits
behind `services/documents/parsing.py`, so PyMuPDF could be swapped in if the license fits.

### D15 — Deterministic extraction first, AI later — Accepted (M3)
Uploads yield *suggestions* (contact, links, skills from a curated dictionary, education, GPA),
each citing the source line. Nothing reaches the profile until the user ticks it on the
review screen; applying fills gaps and never overwrites confirmed values silently.
Experience and projects are left to AI-assisted extraction (M5), since layout heuristics for
them are unreliable. Ambiguous skill words (Spring, Express, Go, Ruby…) only count inside a
skills section. Year-only dates produce no month rather than an invented one.

### D16 — Documents: one table, local storage, reject unreadable files — Accepted (M3)
One `documents` row holds file metadata, parsed text and the extraction JSON (simpler than a
separate extractions table for one-to-one data). Files live under `storage/<user_id>/` with
server-generated names (gitignored) behind a `FileStorage` interface (S3 later). Type is
detected from content (magic bytes plus DOCX container checks), not filename. Macro-enabled,
password-protected and unparseable files are rejected at upload, because they'd also be
useless on job applications. The same file can't be uploaded twice per user (sha256).
Files are not yet encrypted at rest; that waits for the vault key infrastructure (M10).

### D17 — Retrieval v1: Postgres full-text search over heading chunks — Accepted (M4)
Markdown is split at `#`–`###` headings into chunks that keep their heading trail
("Experience > Example Corp"), so every snippet has a source. Search uses a generated,
GIN-indexed `tsvector` (headings weighted above body) with an OR query and `ts_rank_cd`.
Why not embeddings yet: no AI provider exists until M5, keyword search is free, exact and
explainable, and a personal knowledge base is small. Weakness: synonyms ("challenge" vs
"obstacle") don't match. pgvector embeddings can be added behind the same `retrieve()`
function and blended with FTS scores. The answer library uses the same search on questions;
answers with a company set are only suggested for that company.

### D18 — AI providers: official SDKs, one router, consent-gated fallback — Accepted (M5)
API providers use their official SDKs (`anthropic`, `openai`, `google-genai`; Apache-2.0)
with the user's own key passed explicitly, so ambient server credentials are never used.
CLI providers run the user's own signed-in `claude` / `codex` in a sandbox (empty temp dir,
env allowlist that strips API keys so plan usage never silently becomes API billing, prompt
on stdin). Claude Code's `--bare` mode is avoided because it ignores subscription login.
The router owns policy: fallback off by default; plan/local → paid API needs a second
opt-in; refusals are never retried elsewhere; invalid output and timeouts get one retry;
output is re-validated with `jsonschema`. Limits are daily requests and monthly tokens,
because providers report those reliably and dollar estimates would be guesses. Anthropic
requests on current models enable server-side refusal fallback (`fallbacks: "default"`),
billed to the same key. OpenAI and Gemini have no default model; the user picks from the
list the connection check returns.

### D19 — Interim secret encryption before the vault — Accepted (M5)
API keys are encrypted with AES-256-GCM (`cryptography`) using one app key from
`SECRETS_KEY` or a gitignored dev key file, with the user id and purpose as associated data.
Each row stores a `key_id` so M10 can re-encrypt under per-user data keys (D8). Saving a key
needs a password confirmed in the last 5 minutes.

### D20 — Job discovery: public board APIs, shared jobs, per-user boards — Accepted (M6)
Sources are only documented public endpoints on fixed hosts: Greenhouse Job Board API,
Lever Postings API, Ashby posting API, and the SimplifyJobs internship lists on GitHub
(`raw.githubusercontent.com`). The user supplies a board *name* (or a careers URL on a known
host, from which the name is parsed); arbitrary URLs are never fetched, so there is no SSRF
surface, and redirects are not followed. Postings are public data, stored once in `jobs`
(deduplicated by fingerprint: company without spaces or legal suffixes, title without
bracketed qualifiers, location) with one `job_source_refs` row per board listing. A user
sees a job only through boards they follow. A job closes when no board lists it any more
and reopens if it comes back. A board fetched by anyone in the last 10 minutes is reused
rather than fetched again. Posting dates come from the source (`verified`); none are
inferred from when we first saw a job. Descriptions are stored as plain text.
The SimplifyJobs repo publishes no license file; we read its public data for personal job
searching and link back to the original postings.

**Addendum (post-M17): Jobright lists.**
- **Source:** the public `jobright-ai/<list>` GitHub repositories, read as one README per
  list. The owner and host are fixed, and the user picks only the repository name.
- **Parsing:** the Markdown table is parsed defensively. Only `https://jobright.ai/jobs/info/<id>`
  links are kept, with tracking parameters stripped, and every cell is cleaned and capped.
- **Dates:** the README gives month and day only, so the year is inferred and the date is
  labelled `inferred`, not `verified`.
- **Out of scope:** jobright.ai itself (its site and app) is never fetched or scraped. The
  job link opens Jobright's page for the posting, not the employer's portal.

### D37 — Internship discovery combines trackers and public employer feeds (post-M17)

- Verified the public [Simplify / Pitt CSC feed](https://github.com/SimplifyJobs/Summer2027-Internships),
  Jobright's [software](https://github.com/jobright-ai/2026-Software-Engineer-Internship),
  [data](https://github.com/jobright-ai/2026-Data-Analysis-Internship),
  [product](https://github.com/jobright-ai/2026-Product-Management-Internship),
  and [engineering](https://github.com/jobright-ai/2026-Engineer-Internship) lists, and
  [Internship Radar's JSON](https://github.com/IS-tib/internship-radar) against the app's adapters.
- Import Internship Radar's first-party, open internships to reduce overlap with community
  trackers. Use its fixed public GitHub feed and the existing deduplication and board checks.
- Treat tracker dates as inferred. Existing Simplify-linked verified dates are downgraded
  conservatively because older rows did not record date provenance. A successful direct
  board refresh restores verification once the employer supplies a publication timestamp.
- Use ingestion time for the first-seen filter. Feed publication and polling determine
  availability, so the 24-hour window does not guarantee coverage.


### D21 — Job matching: deterministic checks, rules score, optional grounded AI — Accepted (M7)
Matching runs in three layers. (1) Eligibility checks read the posting with conservative
patterns (no sponsorship, U.S. citizenship, clearance, PhD, graduation years, closed listing,
excluded title words) and compare only with answers the user gave. An unanswered question
is never assumed: it becomes "review", and only a clear conflict is "fail". (2) A rules score
(skills 50, role 20, location 15, type 15) is computed for every visible job and stored per
user in `job_matches`; postings naming fewer than three known skills get skill credit pulled
toward neutral, and are flagged, so a bare title can't score top marks. Results are keyed by
a hash of the candidate facts, the job and a rules version, so refreshes only recompute what
changed. (3) AI scoring is on demand through the provider router (task `evaluate_job_match`).
The request carries labelled candidate facts (skills, education, experience, projects, three
knowledge notes) but never name, contact details, links, or work-authorization and
sponsorship answers; the posting goes in the untrusted context. Strengths must cite supplied
fact ids; uncited ones are dropped and counted. The shown score blends 70% AI with 30% rules
so one model answer can't swing a job from bottom to top; an AI result is marked stale when
the inputs it saw change. Ineligible jobs are never "recommended".

### D27 — Credential backups: scrypt + AES-GCM, stateless two-step import (M13)
Backups use the `cryptography` library's scrypt and AES-256-GCM with the header as
associated data: a standard construction, no custom primitives. scrypt was chosen over
Argon2id because `cryptography` provides it directly; `argon2-cffi` only offers password
hashing, not key derivation. Import is preview-then-confirm with the same file uploaded
twice, instead of holding parsed plaintext on the server between steps. That costs one
extra upload and parse, but an abandoned preview leaves nothing behind. Formats whose
documentation is incomplete (1Password CSV headers, Bitwarden's encrypted-export marker,
the 1PUX Login category) are parsed tolerantly: columns by name, encrypted values by
shape, logins by password field.

### D28 — Automation is opt-in, capped, pausable and never submits (M14)
Background automation is off until the user turns it on. Each step is opt-in on its own.
Discovery and matching are cheap and local. AI scoring has a daily cap because it can spend
the user's plan or API budget. It goes through the existing router, so fallback consent (D5)
still applies. Draft preparation stops at the local preview, like the manual flow (D22).
No setting can submit anything. The emergency pause is per user and needs no password, so
stopping is always one click away. Queued tasks are kept, not deleted, and handlers re-check
the pause between steps. `AUTOMATION_PAUSED=true` stops every worker. Turning automation off
cancels queued work. The worker is a separate process (`python -m app.worker`), not a thread
inside the API. That way a long browser run never blocks requests, and the API can restart
without losing tasks.

### D29 — Reports are allow-listed summaries, delivered in-app or by SMTP (M15)
The report builder reads only counts, job titles and companies, application statuses, AI usage
totals and task outcomes. It never touches the vault, profile answers, documents, mail or
AI-written text. Even question text is left out of reports and alerts. Questions can be
sensitive, and the app shows them after sign-in. Reports are plain text, so job-board text
can't inject HTML, and that text is flattened to one line with control and bidi characters
removed. Every report is kept in an in-app outbox. Email is optional, through standard-library
SMTP configured by env vars, so there is no paid service and no new dependency. It requires TLS
for remote servers and goes only to the account's own address. A configurable recipient would
let the app mail arbitrary people. Urgent alerts for new questions are limited to one an
hour. The automation pause doesn't hold reports, since they only read; the global switch
does.

### D30 — Recruitment mail: opt-in, keyword-scoped, rules not AI, bodies never stored (M16)
Tracking is off until the user turns it on for a mailbox. Gmail is queried with
recruitment keywords, so other mail is never downloaded; Graph has no equivalent filter,
so its results are filtered locally before anything is kept. Messages are classified by
deterministic rules, not AI. The text is untrusted (phishing, prompt injection), rules
are free and predictable, and a wrong label is easy to correct in the inbox. Precedence
handles the common overlap: a rejection usually thanks you for applying. Bodies are read
in memory and dropped. Only the sender, cleaned subject, a 300-character snippet,
category, deadlines and the provider's own link are kept. A message updates an
application's outcome only when it clearly names exactly one of the user's applications,
isn't flagged as a possible scam, and is newer than the last update. Anything ambiguous is
left for the user to link. Verification-code mail is skipped, because it belongs to the
portal flow (D26).

### D31 — Submission modes are two-key and practice-only (M17)
Review and Autonomous modes exist, but the only submission target is the local practice
portal. No adapter sends anything to an employer, because none was authorized and building
one means handling real ATS terms, accounts and anti-bot rules. Changing mode needs a
password check within five minutes. Autonomous needs two keys: the server owner raises
`MAX_OPERATING_MODE` (default `review`) and the user explicitly acknowledges it.
Submissions are idempotent by request id and by status, so an application is never
submitted twice. They're capped per day, refuse anything with missing fields or pending
questions, and are recorded in the append-only event history. The emergency pause is
re-checked between preview and submit.

### D32 — Production hardening for a local-first app (M17)
- **Rate limits:** per-IP limits on login and registration live in process memory. That's
  right for one local process, and the deployment docs say what a hosted setup needs.
  `X-Forwarded-For` is trusted only from the loopback proxy, using its last hop.
- **Headers:** standard security headers, and `no-store` on every API response.
- **Account deletion:** needs the password and the email typed again. It relies on the
  existing cascade from `users`, revokes Gmail grants first and deletes files afterwards.
  The wrapped vault key goes with the account, so stray ciphertext becomes unreadable.
- **Route sweep:** a test walks the OpenAPI schema and asserts that every non-public route
  rejects unauthenticated requests, so a new route can't silently ship without `AuthDep`.

### D33 — Pay: a hard minimum and tailored salary answers, by rules (post-M17)
- **Minimum pay:** the profile holds one minimum in USD per hour. Matching marks a job
  ineligible only when its *posted* pay is entirely below the minimum. Unposted pay never
  blocks a job, because most lists don't post it.
- **Reading pay:** posted pay comes from the board's salary field (read leniently) or the
  description. A description amount needs a `$` and an explicit period, so "$10M funding"
  isn't read as pay. Other currencies are ignored rather than converted.
- **Salary-expectation answers:** these are composed by rules from the posting and the
  minimum. They are never sent to AI, never ask for less than the minimum, and are approved
  per application. They're kept out of the shared answer library, because pay differs by
  role.
- **Pay history:** questions about current or past pay aren't drafted. Answering them, or
  not, is the user's call.

### D36 — One-click AI sign-in through the official CLIs, and a daily budget (post-M17)
- **The ask:** the user wanted "log in and it connects", plus a usage percentage.
- **Sign-in through the official tools:** there is no sanctioned way for a third-party app
  to sign in to a Claude or ChatGPT *plan* itself. Collecting passwords or reusing the
  CLIs' tokens is ruled out. So "Log in" runs the official CLI's own sign-in: the user
  signs in on Anthropic's or OpenAI's page and the CLI keeps the credentials, as in D5.
- **Finding the CLIs:** they're found even when only an editor extension ships them.
- **The percentage:** neither CLI reports remaining plan usage reliably, so a true "% of my
  plan" can't be measured. The owner chose a share of a daily request budget instead:
  exact, predictable, and enforced before any provider runs.
- **Advanced settings:** API keys, local models, fallback and order stay available under
  Advanced.

### D35 — State locations match as whole words (post-M17)
- **Problem:** a preference like "California" has to match how postings write places
  ("San Francisco, CA"), and a substring search for "CA" also hits "Chicago".
- **Matching:** a US state name or code expands to word-bounded patterns: the full name,
  common shorthand (NYC, Bay Area), and the postal code after a comma. The same pattern
  text runs in Python (scoring) and PostgreSQL `~*` (the jobs filter), so both agree.
- **Washington:** "Washington" means the state (`, WA`), not Washington, DC.
- **Other places:** any other place keeps the original substring matching.

### D34 — Résumé experience and projects by layout rules, reviewed (post-M17)
- **How it works:** the M3 extractor now also suggests work experience, projects and
  location. An entry starts at a line with a date range (or a single dated term on a line
  naming a role). The line above, or below, supplies the company and title. Bullets become
  the description, with wrapped lines rejoined.
- **Why rules, not AI:** the résumé stays on the machine, and the output is predictable.
  Mistakes are caught on the review screen, where every entry is editable and
  incomplete ones start unticked.
- **Not supported:** unusual layouts (two columns, tables) produce fewer suggestions, not
  wrong saved data.
- **Applying:** applying fills gaps in matching entries and never overwrites confirmed
  values, so re-reading a résumé is safe.

### D13 — Use 127.0.0.1, not localhost, for local services — Accepted (M2)
On Windows, `localhost` resolves to IPv6 `::1` first; Docker publishes IPv4 only, so every new
DB connection waited ~2 s. Switching to 127.0.0.1 cut the test suite from 73 s to 4 s.

### D3 — Task queue: a small Postgres queue — Accepted (M14)
Celery does not officially support Windows, and the local worker *must* run on the
Windows host (Playwright windows, the user's Claude Code and Codex logins). Options were
(a) Celery with workers in Docker plus `--pool=solo` locally, or (b) a Postgres-backed queue.
Chosen: (b), written in-house in about 150 lines (`services/automation/queue.py`) rather than
adding Procrastinate. A `task_runs` table holds the queue. Claims use `SELECT … FOR UPDATE SKIP
LOCKED`. Each claim carries a lease, so a crashed worker's task is requeued. Retries back off
exponentially, and a unique idempotency key makes enqueueing safe to repeat. Tasks are durable
in the same database and the same backups, and there's no broker to run. Redis stays in
`docker-compose.yml` but is unused. It may come back for rate-limit counters (M17) or be
removed.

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

### D22 — Playwright dry runs use a trusted local form (M8)

Python Playwright runs headless Chromium in an isolated, non-persistent context.
The runner fulfils the fixed preview URL from memory and aborts other page requests.
It blocks service workers and sets a content security policy that disallows form
submission and external resources. Job and user-supplied URLs never enter the
runner. This keeps the dry-run browser away from employer portals and removes the
need to resolve or validate a remote target in this milestone.

The runner fills known fields from the owner's confirmed profile and attaches that
owner's default résumé directly from Documents. Required values without a known
answer remain blank for review. PostgreSQL records one draft per owner and job,
a timeline with retry deduplication, and the latest screenshot for authorized review.
The test suite provides synthetic ATS variants in memory. The app uses a generic
local preview for every job.

Playwright references [network routing](https://playwright.dev/python/docs/network),
[file inputs](https://playwright.dev/python/docs/input), and
[Chromium installation](https://playwright.dev/python/docs/browsers).

### D23 — Application drafts are composed from verified passages (M9)

The user can request a suggestion for an open-ended question. The existing AI router
receives the question, company and a small selection of passages from the user's
knowledge base and eligible saved answers. Sensitive questions and source content
that matches the sensitive-data filter stay local. No profile, résumé or source paths
are sent. Each suggestion is assembled by the server from source passage IDs returned
by the model. This allows deterministic provenance checks. The user reviews the
relevance and can rewrite an answer before approving it.

Every clarification requires approval or skipping before the local browser resumes.
Reusable approvals create an answer and first version in the same transaction.
Company scope is the default. Manually approved sensitive answers stay attached
to that application. The provider schema uses supported Structured Outputs types, with
duplicate IDs checked in the service. [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs#supported-schemas)

For profile-backed drafts, the router receives selected, filtered passages from the user's
confirmed Profile experience, projects, and skills. Company-interest drafts require employer
posting excerpts and candidate evidence. The server validates cited source IDs. Composed
wording remains pending for human review and is excluded from automatic approval. The
original extractive workflow still applies to questions supported by notes alone.


### D24 — Career vault key lives in Windows Credential Manager (M10)

On Windows development installations, the native keyring backend stores the master key.
The first vault write creates it if the database has no wrapped keys. A missing key for an
existing vault is an error. Explicit `VAULT_MASTER_KEY` is supported for other deployments.
Each user has a fresh AES-256 key wrapped with the master key. Account ciphertext is bound
to the owner and account UUID. The username uniqueness index uses a keyed digest.

Accounts can be saved manually with a supplied password or a CSPRNG-generated one.
A session authenticated in the last five minutes is required for create, edit, reveal and
delete. Audit events record account UUIDs and actions. Existing M5 AI provider keys retain
their existing encryption so installed providers remain usable.

[Python keyring supported backends](https://keyring.readthedocs.io/en/latest/)

### D25 — Mail provider consent uses session-bound Authorization Code and PKCE (M11)

Gmail asks for `gmail.readonly` and checks the Gmail profile. Outlook uses the common
Microsoft authority with delegated `Mail.Read`, `User.Read` and `offline_access`, and
checks Microsoft Graph's `/me` endpoint. The provider callback and API endpoints are fixed.
A hashed state and encrypted verifier expire after ten minutes and bind to the initiating
JobApplier session. Each user can connect one mailbox per provider.

The vault encrypts access and refresh tokens. Checking a connection refreshes expiring
tokens and retains a replacement refresh token when the provider rotates it. Gmail disconnect
requests single-grant revocation. Outlook disconnect removes only this app's local tokens,
since Graph session revocation signs the user out across other apps as well.

[Google OAuth web server guide](https://developers.google.com/identity/protocols/oauth2/web-server) ·
[Microsoft OAuth code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow) ·
[Graph session revocation semantics](https://learn.microsoft.com/en-us/graph/api/user-revokesigninsessions?view=graph-rest-1.0)

### D26 — Portal registration and sign-in are local practice workflows (M12)

The browser loads one trusted synthetic origin via Playwright routing and aborts other
requests. The practice site creates a synthetic identity only when the user authorizes
registration for the run. A mock mailbox holds a time-limited registration message in
memory. The verification service accepts only one matching sender, recipient, subject
and time window. It leaves other messages untouched.

A valid encrypted Playwright state is reused for the same user and login hostname.
On expiration, the practice browser can try the saved login. The workflow stops for
CAPTCHA, MFA, a rate limit or a rejected login. The mock portal lives in memory, so the
start of a new backend process resets its server-side accounts.

[Playwright authentication and storage state](https://playwright.dev/python/docs/auth)


### Automation freshness and Greenhouse submission discovery

The worker considers a posting for automated drafting only if the employer/source supplied
a verified publication timestamp within the last 24 hours. First-seen and updated dates
remain separate. The worker also checks user filters, current eligibility and minimum score
before working on a queued draft. The Greenhouse adapter checks up to 20 public job-detail
records per board refresh when a recently edited listing omits its publication date.

Greenhouse advertises unauthenticated board reads and requires a Job Board API key for
documented application POSTs. The practice submission flow remains the default until an
employer-authorized board or sandbox can be used to validate an integration.
[Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html#submit-an-application)


### Live updates for followed boards

Use the public employer job postings APIs for the searchable starter directory. Following
a board is a separate user action. The Jobs page initially shows verified publication
dates from the past 24 hours. The active list polls the app database every 30 seconds.
While visible it also requests due board checks once per minute, three boards at a time,
and refreshes after results come back. Provider checks still share the existing
ten-minute cooldown across users and worker processes, including after errors.
A transaction-level advisory lock serializes checks of the same board.

[Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) ·
[Ashby public postings API](https://developers.ashbyhq.com/docs/public-job-posting-api)


### Live employer forms (Greenhouse, Lever, Ashby)

The browser engine fills the employer's own public form. Tests use local copies of each
system's form. Live use requires `EMPLOYER_SUBMISSION=true`; the code default is off.

- A live preview fills the form and never presses Submit. Its network policy blocks every
  write request except the Ashby form-definition read.
- A submission may write only to the employer system, upload storage and CAPTCHA
  providers.
- The app stores a signature of the reviewed form and answers. Before Submit, it fills
  the form again and compares. If anything differs, it returns the application to
  Review with a new preview instead of sending.
- Autonomous live sending needs its own opt-in. A practice opt-in does not carry over.
- Security checks, CAPTCHAs, email verification and sign-in stop the run as "Action
  needed" with a link to the employer page. The app never tries to get past them.
- Workday asks applicants to sign in and shows a Cloudflare check to automated
  browsers. Live Workday postings are therefore marked manual.
- Questions addressed to AI agents in job pages are treated as untrusted and skipped.


### Employer sites, accounts and email verification

At the user's request, JobApplier applies on any employer's own careers site and on live
Workday, creating accounts where the site requires one.

- Job boards and aggregators (jobright.ai, LinkedIn, Indeed and similar) stay manual.
  Private and IP addresses are refused.
- A run stays on the posting's registrable domain. Following the employer's own Apply
  button may add the domain it leads to, for example the employer's iCIMS page.
- Workday and employer-site previews may sign in, create the account and save form pages.
  They never press the final Submit.
- Every created account uses one shared password per user, the user's choice. It is
  generated from the OS random source (`secrets`), never by an AI model. It is kept in the
  vault as "Shared password for employer sites" and shown on the Accounts page after a
  password check. It is never emailed: a password in an inbox would expose every account.
- Verification emails are read from Gmail. Only senders on the employer's domain or a
  known hiring system count, only links back to the same domain are opened, and codes
  are typed, never logged or sent to AI.
- Autonomous mode sends only Greenhouse, Lever and Ashby forms on its own. Every other
  system waits for the user's Submit.
- When Submit was pressed but no confirmation appeared, the application becomes Action
  needed instead of being retried, to avoid duplicate applications.
- Applications are prepared for every eligible role matching the user's title keywords.
  The match score only orders the queue; without keywords the score threshold applies.


### Role relevance beyond title keywords

Fresh, eligible internships whose titles miss the user's keywords (for example "Engineering
Intern") are judged in batches of up to 20 per check (every 10 minutes while auto-apply is on). The question is whether the
role mainly involves building software and would help a software-engineering résumé.

- The AI request carries only the user's target titles and the postings, which are marked
  as untrusted. It never includes the user's name, contact details or profile.
- Without a working AI provider, a rules check decides instead: three or more concrete
  programming signals in the posting, and no clearly non-software title.
- Verdicts are stored on the match (`relevance`, `relevance_reason`), and each role is
  judged once. Relevant roles count as "in the user's field" for drafting.
- Hardware-leaning titles (electrical, hardware, mechanical, circuit, PCB, FPGA, RF and
  similar) are judged too, even when they match a keyword: "Electrical Design and Embedded
  Software Intern" names software but is mostly board work. The rules check passes such a
  role only with five or more programming signals including a real language (Python, C++,
  Java and so on), not tools like MATLAB alone.

### Transcripts on application forms

An upload field labelled transcript, academic record or grade report gets the user's default
transcript; résumé and CV fields get the default résumé. Other uploads (cover letters,
portfolios) are never generated or guessed. The transcript goes only to a form that asks
for one, is never sent to an AI provider, and its digest joins the reviewed-preview
signature only when it was attached, so adding one doesn't void earlier previews.

### Eligibility screening on full postings (M19)

Every source today is a GitHub list with titles only, so screening fetched nothing it could
judge (AUDIT.md). Screening now runs inside each automation check:

- **Cheap first.** A SQL shortlist (open, posted within `apply_within_days`, not dismissed or
  already ineligible, a technical-looking title) caps network work; up to 25 postings per
  check are fetched. No AI call happens in this pass.
- **Public job data, not page scraping.** Greenhouse, Lever, Ashby, SmartRecruiters,
  Workday and Oracle Recruiting publish each posting as JSON; other career sites usually
  embed a schema.org `JobPosting`. Only public https hosts are fetched (the same check as
  application targets), redirects are re-checked, responses are size-capped, and a 429 or
  5xx leaves that host alone for the batch and retries after 6 hours. A 404 or an empty
  Oracle result marks the posting closed.
- **Mandatory requirements reject; preferred ones never do.** The reader tags each
  sentence as required, preferred or body (by heading and by words like "preferred" or "a
  plus") and keeps it as the check's excerpt. PhD-only, master's-only, a graduation window
  that excludes the user, more years of professional experience than the user's limit
  (coursework doesn't count against them), majors that exclude the user's, a different
  internship season, new-grad/full-time/apprentice roles (when internships-only is on),
  countries outside the user's list and closed postings all fail. Missing profile facts
  turn a check into "review", never a guess.
- **Relevance is separate from eligibility.** A 0–100 rules score (interest areas in the
  title and posting, distinct coding signals, the user's skills, penalties for non-software
  and hardware roles) files each eligible role into apply (≥75), review (55–74) or skip.
  Review-band roles with a full posting are re-scored by AI in batches of 20; an AI score
  stands until the posting or profile changes. Drafting needs `eligible` *and* the apply
  band, so a high score never overrides a failed requirement.
- **Title keywords no longer gate drafting.** They still filter the Jobs list and feed the
  match score; interests drive relevance. The 24-hour freshness window became
  `apply_within_days` (default 14), since closed postings are detected directly.

## Application states (M20)

- **The existing statuses stay; the spec's stages are a view of them.** The detailed
  statuses (awaiting answers, needs review, preview ready…) drive the UI and say what to do
  next. `states.stage` maps each one to the spec's pipeline stage. Before an application
  exists, a job's stage is its screening result.
- **One place changes a status.** `states.move` checks a fixed transition table and records
  an event. A transition outside the table is a bug and raises.
- **Submit is never pressed twice.** `filling` is committed before the browser opens and
  `confirming` just before Submit is pressed, re-read under a row lock so only the run that
  set `filling` can press. A run or retried task that finds `confirming` can't know the
  outcome, so the application becomes `submission_unverified`. Crashing in `filling` returns
  it to the reviewed preview, because nothing was sent but the user should decide.
- **Submitted needs evidence.** The employer's confirmation text, a confirmation email
  received after the press (already filtered for confidence and spoofing), or the user's
  word. The evidence is stored with the application.
- **Duplicates by posting, not by role name.** The key is the system, board and posting
  id, or the Workday requisition id, so one requisition listed under several locations
  counts once. Different requisitions with the same title stay separate: they can be
  different teams. Employer-site URLs keep only id-like query parameters.
- **Unconfirmed submissions can't be dismissed, re-previewed or re-approved**, and they
  appear in the daily report's "needs you" list.
