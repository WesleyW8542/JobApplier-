# Changelog

## [Unreleased] — Milestone 2: Authentication & candidate profiles
### Added
- PostgreSQL persistence with SQLAlchemy 2 and Alembic migrations.
- Account registration, login, logout and re-authentication with argon2id and server-side sessions.
- Login lockout, timing-equalized login, Origin-based CSRF protection.
- Candidate profile API and editor (contact, work eligibility, education, experience, projects, skills, preferences).
- Login and register pages, auth-gated dashboard, user menu.
- Cross-user isolation test suite.
### Changed
- Frontend calls the backend same-origin through a Next.js `/api` rewrite (`BACKEND_URL`).
- Local service URLs use 127.0.0.1 (fixes a 2 s IPv6 fallback per DB connection on Windows).
- System status reports live database health.

## 0.1.0 — Milestone 1: Project foundation (`af0b799`)
### Added
- FastAPI backend skeleton with health and system-info endpoints, request IDs, redacted JSON logging.
- Provider-agnostic contracts for AI providers, job sources (with dedup fingerprinting) and email providers.
- Next.js 16 + Tailwind 4 frontend shell with navigation for all planned sections and a live system status panel.
- Docker Compose for PostgreSQL (pgvector) and Redis.
- Project documentation and agent entry points (CLAUDE.md, AGENTS.md).
