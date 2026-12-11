# Handoff

_Last updated: 2026-12-11, end of Milestone 3 (Claude Code)._

## State
Milestone 3 is implemented and verified, **not committed**. The owner reviews and commits
manually. Do not start Milestone 4 until the owner says so.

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

## Next recommended tasks (Milestone 4)
1. `knowledge_files` (path, markdown content) with CRUD API; folder-style paths; size limits.
2. Import a folder or Obsidian vault (.md files as a zip upload); seed templates
   (`experience.md`, `projects.md`, `behavioral_stories.md`, …) from `examples/knowledge-base/`.
3. Retrieval v1: split markdown by headings into chunks; keyword/BM25-style scoring with
   Postgres full-text search; return chunks with source references (file + heading).
4. Answer library: `answer_library` + versions; categories; company-scoped flag.
5. Knowledge Base page: file tree, markdown editor with preview, search box using retrieval.
