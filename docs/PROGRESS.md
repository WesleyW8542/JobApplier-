# Progress

**Current milestone:** 1, Project foundation: complete, awaiting owner review and commit.
**Next:** 2, Auth & profiles (needs Docker/Postgres running).

## Done (Milestone 1)
- FastAPI app factory, `/api/health`, `/api/system/info`, request IDs, CORS
- Structured JSON logging with secret redaction; Uvicorn access log disabled
- Settings via pydantic-settings, `DEFAULT_OPERATING_MODE=dry_run`
- Core contracts: AI provider, job source + dedup fingerprint, email provider
- Next.js 16 shell: sidebar with 13 sections, Overview with live backend status, honest
  placeholder pages for future milestones
- Docker Compose (Postgres 17 + pgvector, Redis 7, localhost-only)
- Docs set + CLAUDE.md / AGENTS.md

## Test status
Backend: 19 passing (pytest), ruff clean. Frontend: lint, typecheck and build passing.

## Known issues / limitations
- No persistence or auth yet. All pages except Overview are placeholders.
- The header's "Dry run" badge is static until per-user modes land (M2/M14).
- `fastapi.testclient` emits a Starlette deprecation warning about `httpx`. Harmless.
- Docker Desktop needs WSL2 (installed) + a reboot before first use.
