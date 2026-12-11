# Handoff

_Last updated: 2026-12-11, end of Milestone 2 (Claude Code)._

## State
Milestone 2 is implemented and verified, **not committed**. The owner reviews and commits
manually. Do not start Milestone 3 until the owner says so.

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

## Next recommended tasks (Milestone 3)
1. `documents` + `document_extractions` models and migration; local file storage under
   `storage/<user_id>/` (gitignored), sha256, size cap, MIME sniffing (PDF and DOCX only).
2. Parsing with PyMuPDF and python-docx; deterministic extraction of contact, education and skills
   first (no AI yet, since AI arrives in M5).
3. Documents page (upload, preview, replace, delete) and an extraction review screen that
   copies confirmed values into the profile.
