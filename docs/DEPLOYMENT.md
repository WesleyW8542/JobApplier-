# Deployment

JobApplier is built to run **on your own Windows PC**. The browser agent, your Claude Code
or Codex login and the vault master key all live there (D3, D5, D24). This guide covers
that local setup, running the worker unattended, backups, and what a hosted deployment
would still need.

## Local install (Windows 11)

Prerequisites: Git, Python 3.12+ (3.13 tested), Node.js 20+, Docker Desktop.

```powershell
git clone https://github.com/WesleyW8542/JobApplier-.git
cd JobApplier-
copy .env.example .env          # edit: change the database password before first start

docker compose up -d            # Postgres 17 + pgvector (Redis is started but unused)

cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m playwright install --only-shell chromium
.\.venv\Scripts\alembic upgrade head

cd ..\frontend
npm install
npm run build
```

Run three processes (three terminals, or Task Scheduler as below):

| Process | Command (from) | Port |
|---|---|---|
| API | `.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` (`backend`) | 8000 |
| Web | `npm run start` (`frontend`) | 3000 |
| Worker | `.\.venv\Scripts\python -m app.worker` (`backend`) | none |

Open http://localhost:3000 and create an account. Keep the API bound to `127.0.0.1`. The
web server proxies `/api` to it, and nothing else should reach it.

## Run the worker unattended

Create a Task Scheduler task:
- **Trigger:** "At log on".
- **Action:** `C:\path\to\JobApplier-\backend\.venv\Scripts\python.exe` with arguments
  `-m app.worker`, starting in `C:\path\to\JobApplier-\backend`.
- **Settings:** tick "If the task fails, restart every 1 minute".

Run it as your own user, because the worker needs your Credential Manager entry and your
AI CLI logins. Stopping the task stops automation. **Pause all automation** in the app, or
`AUTOMATION_PAUSED=true` in `.env` followed by a worker restart, stops it without stopping
the process.

## Configuration reference

All settings are environment variables (see `.env.example`). The important ones:

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | local compose DB | Use `127.0.0.1`, not `localhost` (D13) |
| `SECRETS_KEY` | dev key file | Base64 of 32 bytes; required in production; encrypts AI API keys |
| `VAULT_MASTER_KEY` | Credential Manager | Optional override for the vault key; keep it out of the repo |
| `ENVIRONMENT` | development | `production` makes session cookies Secure and requires `SECRETS_KEY` |
| `CORS_ORIGINS` | localhost:3000 | The exact web origin(s) |
| `MAX_OPERATING_MODE` | `review` | Highest mode a user may choose; `autonomous` must be set deliberately |
| `AUTOMATION_PAUSED` | false | Global stop for every worker |
| `SMTP_*`, `APP_URL` | unset | Optional email delivery for reports (TLS required for remote hosts) |
| `GMAIL_*`, `OUTLOOK_*`, `EMAIL_OAUTH_ORIGIN` | unset | Mailbox OAuth apps, see EMAIL_SETUP.md |
| `LOGIN_IP_LIMIT`, `REGISTER_IP_LIMIT` | 20 / 10 | Per-IP limits (per 10 min / per hour) |

## Backups and recovery

- **Database:** `docker compose exec postgres pg_dump -U jobapplier jobapplier > backup.sql`.
  Encrypted columns stay encrypted in the dump.
- **Keys:** the database alone can't decrypt the vault, mailbox tokens or AI keys. Keep
  these safe and **separate** from the dump:
  - the Windows Credential Manager entry (or `VAULT_MASTER_KEY`);
  - `secrets/app.key` (or `SECRETS_KEY`).

  Losing them makes those secrets unrecoverable. Use the in-app encrypted credential backup
  (M13) as a second copy of your logins.
- **Files:** `storage/` holds uploaded documents (not encrypted at rest; see SECURITY.md).

## Upgrading

```powershell
git pull
cd backend; .\.venv\Scripts\python -m pip install -e ".[dev]"; .\.venv\Scripts\alembic upgrade head
cd ..\frontend; npm install; npm run build
```

Restart the API, web server and worker. Tasks left running by the old worker are
requeued after their lease expires (15 minutes by default).

## Hosted deployment: not supported yet

The code has seams for it (D3's queue, `FileStorage`, provider adapters), but a hosted
deployment needs work that isn't done:

- **Rate limits:** the per-IP limits live in process memory. Several API processes need a
  shared store (Postgres or Redis).
- **Vault keys:** the vault master key would move to a KMS.
- **File encryption:** uploaded files need encryption at rest and an object store.
- **Local tools:** local-CLI AI providers and the browser agent must stay on a user's own
  machine (the "hybrid" model in ARCHITECTURE.md).
- **Account flows:** password reset and email verification for JobApplier accounts aren't
  built.
- **HTTPS:** terminate TLS in front of both servers and set `ENVIRONMENT=production`, which
  makes session cookies Secure and refuses to start without a real `SECRETS_KEY`.
