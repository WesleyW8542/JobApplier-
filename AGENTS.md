# AGENTS.md

Shared instructions for any coding agent (Codex, Claude Code, …) working on JobApplier.

## Start here
1. `docs/HANDOFF.md`: current state and next tasks
2. `docs/ROADMAP.md`: milestones · `docs/PROGRESS.md`: done / known issues
3. `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`: how and why
4. As needed: `DATABASE`, `SECURITY`, `AI_PROVIDERS`, `TESTING`, `CREDENTIAL_VAULT`,
   `EMAIL_INTEGRATION`, `AUTHENTICATION_WORKFLOWS`, `PRIVACY` (all in `docs/`)
5. Next.js 16 has breaking changes: read `frontend/AGENTS.md` and the bundled docs in
   `frontend/node_modules/next/dist/docs/` before writing frontend code.

## Hard rules
- **Never commit, push, merge or rewrite git history.** The owner commits each milestone.
- Work one milestone at a time. At the end: run tests, review the diff, check for secrets,
  update docs (PROGRESS, HANDOFF, CHANGELOG), report, give the git commands, then **stop**.
- No real personal data, credentials, resumes or mailboxes in the repo. Synthetic fixtures only.
- Never submit real job applications without the owner's explicit authorization.
- Never bypass CAPTCHA, MFA, anti-bot measures or rate limits. Pause and ask instead.
- AI providers never receive passwords, tokens, cookies or verification codes.
- Never fabricate candidate information, metrics, or usage numbers.
- Verify official docs before implementing an external integration; record the decision in `DECISIONS.md`.

## Conventions
- Backend: Python 3.12+, FastAPI, Pydantic v2, ruff (line length 100). Routes stay thin;
  logic goes in `app/services`. Every private query is scoped by `user_id`; private routes use
  `AuthDep` and get the user from the session, never from the URL. Add an isolation test for each new resource.
- Frontend: TypeScript strict, App Router, Tailwind, `lucide-react` icons. No fake data in UI:
  show an empty state instead.
- Conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`).

## Commands
```powershell
docker compose up -d                                    # Postgres + Redis
cd backend;  .\.venv\Scripts\alembic upgrade head        # apply migrations
cd backend;  .\.venv\Scripts\alembic revision --autogenerate -m "msg"   # after model changes
cd backend;  .\.venv\Scripts\python -m uvicorn app.main:app --reload
cd backend;  .\.venv\Scripts\python -m pytest; .\.venv\Scripts\ruff check .
cd frontend; npm run dev | npm run lint | npm run typecheck | npm run build
```
