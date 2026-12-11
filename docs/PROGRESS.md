# Progress

**Current milestone:** 2, Auth & profiles: complete, awaiting owner review and commit.
**Next:** 3, Documents (upload, parsing, extraction review).

## Done
### Milestone 1: Foundation (commit `af0b799`)
FastAPI and Next.js skeletons, redacted JSON logging, core contracts (AI, job sources, email),
docs, Docker Compose.

### Milestone 2: Auth & profiles
- SQLAlchemy 2 models + Alembic migration: `users`, `sessions`, `candidate_profiles`,
  `education`, `experiences`, `projects` (all private tables: `user_id` FK, index, cascade)
- Auth API: register, login (lockout + timing equalization), logout (server-side revocation),
  `me`, re-auth for sensitive operations; httpOnly session cookie; Origin-based CSRF check
- Profile API (`GET`/`PUT /api/profile`), session-scoped, with validation (URLs http(s) only,
  YYYY-MM dates, bounded lists, blank → "not answered")
- Frontend: login and register pages, auth gate (`proxy.ts` + `AuthProvider`), user menu and sign
  out, full Candidate Profile editor; `/api` rewritten same-origin to FastAPI
- System status now reports real database health

## Test status
Backend: 41 passing (auth 12, profile 6, isolation 4, plus M1 suites), ruff clean. Tests run
against `jobapplier_test`, built via the real migrations. Frontend: lint, typecheck and build
passing. End-to-end auth and profile flow verified through the Next.js proxy with curl.

## Known issues / limitations
- No browser-level (Playwright) UI tests yet; UI was verified by build and HTTP checks.
- No password reset or email verification for our own accounts yet (needs email sending, M15).
- Lockout is per account (a known email can be locked out temporarily); per-IP limits come in M17.
- Header "Dry run" badge is static until per-user modes (M14).
- Job targeting preferences (titles, keywords, thresholds) are deferred to M6 and M7.
