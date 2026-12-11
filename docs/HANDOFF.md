# Handoff

_Last updated: 2026-12-11, end of Milestone 1 (Claude Code)._

## State
Milestone 1 is implemented and verified, **not committed**. The owner reviews and commits
manually. Do not start Milestone 2 until the owner says so.

## Environment notes (Windows 11 dev box)
- Python 3.13 via `py` launcher; backend venv at `backend/.venv`.
- Node 26 LTS at `C:\Program Files\nodejs` (restart VS Code if `node` isn't on PATH).
- winget lives at `%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe` (not on agent PATH).
- Docker Desktop + WSL 3.0.5 installed. A reboot is needed, then open Docker Desktop once.

## Next recommended tasks (Milestone 2)
1. Add SQLAlchemy 2 + Alembic + psycopg; `core/db.py`; first migration (users, sessions, profiles).
2. Implement D2 (backend sessions, argon2id) and settle it in DECISIONS.
3. Profile CRUD API + Profile page; `get_current_user` dependency on every private route.
4. Isolation test harness (two users) that later milestones extend.
