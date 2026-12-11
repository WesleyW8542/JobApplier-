# JobApplier

An AI-assisted job discovery and application platform. It finds recently posted
jobs, scores them against a candidate's confirmed profile, prepares applications with
grounded, personalized answers, and asks the candidate whenever it isn't sure.

> **Status: Milestone 15 of 17.** Accounts, the candidate profile, resume/transcript upload
> with reviewed auto-extraction, a searchable Markdown knowledge base with an answer library,
> interchangeable AI providers (your own Claude Code/Codex plan, API keys or local models),
> job discovery from public job boards you follow, explained match scoring, and local application
> previews with answer review work end to end. The app now includes an encrypted credential
> vault with encrypted backup and password-manager import/export, Gmail and Outlook
> connection setup, a local practice portal, a background worker with an emergency pause,
> and daily reports.
> See
> [docs/ROADMAP.md](docs/ROADMAP.md). Nothing here submits real applications yet.

## Planned features
- **Job discovery** from permitted sources (Greenhouse, Lever, Ashby, public internship lists), deduplicated, with verified posting dates
- **Hybrid matching**: deterministic eligibility checks first, AI reasoning second, explained 0–100 scores
- **Application agent** (Playwright) with deterministic field mapping and AI for open-ended questions
- **Grounded answers** from the candidate's own Markdown knowledge base, never fabricated
- **Clarification inbox**: sensitive or uncertain questions always go to the human
- **Interchangeable AI providers**: Claude Code, Codex, OpenAI, Anthropic, Gemini, local models, with authorized fallback
- **Encrypted credential vault** for career portal accounts, plus Gmail/Outlook OAuth for verification emails and recruitment tracking
- **Three modes**: Dry run (default) → Review → Autonomous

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
PostgreSQL 17 + pgvector · Redis · pypdf · python-docx · Playwright · Docker Compose · pytest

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
Activity**. **Pause all automation** stops it at once. Drafts stop at the local preview, and
nothing is submitted.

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
Application previews use a local form. You add the questions, and AI drafts use passages
from your notes or saved answers. Portal registration and email verification use the practice
site and a mock mailbox. Knowledge search is keyword-based. Extraction is rule-based and requires
text in uploaded PDFs. Password reset is planned.
