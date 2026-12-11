# JobApplier

An AI-assisted job discovery and application platform. It finds recently posted
jobs, scores them against a candidate's confirmed profile, prepares applications with
grounded, personalized answers, and asks the candidate whenever it isn't sure.

> **Status: all 17 roadmap milestones implemented (v1.0.0).** It runs locally on your own
> PC. Application submission (Review and Autonomous modes) targets a **local practice
> portal only**; no employer portal adapter exists. See [docs/ROADMAP.md](docs/ROADMAP.md)
> and the known gaps in [docs/SECURITY.md](docs/SECURITY.md).

## Features
- **Profile and documents:**
  - an accounts and candidate profile;
  - résumé and transcript upload, with extraction you review before anything is saved;
  - a Markdown knowledge base and an answer library.
- **Job discovery** from boards you follow (Greenhouse, Lever, Ashby, and the Simplify and Jobright internship
  lists), deduplicated, with posting-date confidence.
- **Hybrid matching:** deterministic eligibility checks first, optional AI reasoning second,
  explained 0–100 scores.
- **Application previews** in Playwright with your confirmed details and résumé. Questions
  go to a **clarification inbox**, and drafts are grounded in your own notes.
- **Interchangeable AI providers:** Claude Code, Codex, OpenAI, Anthropic, Gemini or local
  models. Fallback needs your consent, and paid fallback needs it twice.
- **Encrypted credential vault:**
  - encrypted backups;
  - Bitwarden and 1Password import/export;
  - practice registration and sign-in with encrypted session reuse.
- **Background worker:** scheduled discovery, matching, AI scoring and drafts, with daily
  limits and a one-click **emergency pause**.
- **Daily reports and urgent alerts,** in the app or by your own SMTP server.
- **Recruitment Inbox:** opt-in Gmail/Outlook tracking that classifies replies, extracts
  deadlines, flags scams and updates application status.
- **Three modes:** Dry run (default), Review and Autonomous. Changing mode needs your
  password, and submission is practice-only.

## Architecture
```mermaid
flowchart LR
  UI[Next.js] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  API --> Q[(Queue)] --> W[Workers: discovery · Playwright agent · email · reports]
  API & W --> AI{{AI provider router}}
  W --> VAULT[Encrypted vault]
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · decisions: [docs/DECISIONS.md](docs/DECISIONS.md)

## Tech stack
Next.js 16 · TypeScript · Tailwind CSS 4 · Python 3.13 · FastAPI · Pydantic · SQLAlchemy · Alembic ·
PostgreSQL 17 + pgvector · pypdf · python-docx · Playwright · Docker Compose · pytest

## Getting started (Windows 11)
Prerequisites: Git, Python 3.12+, Node.js 20+, Docker Desktop.

```powershell
git clone https://github.com/WesleyW8542/JobApplier-.git
cd JobApplier-
copy .env.example .env

docker compose up -d                 # Postgres (+ Redis, currently unused)

cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m playwright install --only-shell chromium
.\.venv\Scripts\alembic upgrade head                      # create tables
.\.venv\Scripts\python -m uvicorn app.main:app --reload    # http://localhost:8000/api/docs

cd ..\frontend
npm install
npm run dev                          # http://localhost:3000 → create an account
```

## Run the background worker

Automation and daily reports run in a separate process. From `backend`, in a second terminal:

```powershell
.\.venv\Scripts\python -m app.worker          # Ctrl+C stops it after the current task
```

Turn automation on and set limits on the **Automation** page; set up reports on **Reports &
Activity**; turn on mailbox tracking in the **Recruitment Inbox**. **Pause all automation**
stops it at once. In Dry run mode drafts stop at the local preview. Review and Autonomous
modes submit only to the local practice portal. To run everything unattended, see
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Run an application preview

Save your candidate profile and upload a résumé in Documents. Open a job from a board
in Jobs, select **Prepare application**, and choose **Run local preview** on the Applications
page. You can review the screenshot, missing fields and activity there. The preview uses a
local form and never submits an application.

Add an application question to pause the draft and review it in **Clarifications**. You can
write an answer or choose **Draft from notes** after configuring a provider under
**AI Providers**. That action sends the question and relevant excerpts to the configured
provider. Review the sources, approve or skip each question, then use **Resume dry run**.

## Career accounts and email

Use **Accounts & Credentials** to save a career login or generate a password. On Windows,
the first vault write initializes the master key in Credential Manager. The **Practice portal**
section runs a synthetic registration and sign-in with a mock mailbox. Authorize account
creation for the run, then run it again to see browser session reuse.

Set up provider consent before connecting a real mailbox. [Email setup](docs/EMAIL_SETUP.md)

## Testing
```powershell
cd backend;  .\.venv\Scripts\python -m pytest; .\.venv\Scripts\ruff check .
cd frontend; npm run lint; npm run typecheck; npm run build
```
See [docs/TESTING.md](docs/TESTING.md).

## Security
AI models never receive passwords, tokens, cookies or verification codes. External
content (job posts, emails) is treated as untrusted. CAPTCHA, MFA and anti-bot measures are
never bypassed. Secrets are redacted from logs. See [docs/SECURITY.md](docs/SECURITY.md)
and [docs/PRIVACY.md](docs/PRIVACY.md).

## License
[MIT](LICENSE) © 2026 WesleyW8542. All runtime dependencies use permissive licenses
(MIT, BSD, Apache-2.0); see [docs/DECISIONS.md](docs/DECISIONS.md) D14 on avoiding AGPL.

## Current limitations
- **Practice targets only:** submission, portal registration and email verification use
  the local practice portal and a mock mailbox. No employer ATS adapter exists.
- **Mailboxes:** New Gmail connections need your own OAuth app registration. Recruitment
  classification is rule-based and English-only.
- **Search and extraction:** knowledge search is keyword-based. Extraction is rule-based and
  needs text in uploaded PDFs.
- **Security gaps:** uploaded files aren't encrypted at rest, and there is no password
  reset. See [docs/SECURITY.md](docs/SECURITY.md) for every known gap.
