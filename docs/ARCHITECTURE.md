# Architecture

JobApplier is a multi-user platform that discovers jobs, scores them against a
candidate's confirmed profile, prepares (and, when authorized, submits)
applications, and asks the user whenever it cannot answer reliably.

**Core principle:** AI *reasons* (matching, ambiguous fields, short answers);
deterministic code *acts* (form filling, scheduling, credentials, submission).

## System overview

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js frontend]
  end
  subgraph Backend["Backend (FastAPI)"]
    API[REST API + authz]
    SVC[Domain services]
    VAULT[Credential vault<br/>restricted]
  end
  subgraph Workers["Workers (queue)"]
    DISC[Discovery]
    APPLY[Application agent<br/>Playwright]
    MAIL[Email verification<br/>+ recruitment tracking]
    REPORT[Daily reports]
  end
  DB[(PostgreSQL<br/>+ pgvector)]
  Q[(Queue broker)]
  AI{{AI provider router}}
  P1[Claude Code CLI]
  P2[Codex CLI]
  P3[OpenAI / Anthropic / Gemini API]
  P4[Local models]
  EXT[Job sources / ATS sites]
  EMAIL[Gmail API / MS Graph]

  UI -->|HTTPS + session cookie| API
  API --> SVC --> DB
  SVC --> Q --> Workers
  Workers --> DB
  DISC --> EXT
  APPLY --> EXT
  APPLY -->|login only| VAULT
  MAIL --> EMAIL
  SVC --> AI
  Workers --> AI
  AI --> P1 & P2 & P3 & P4
```

## Components

| Component | Tech | Responsibility |
|---|---|---|
| `frontend/` | Next.js 16, TypeScript, Tailwind 4 | UI only. No business logic, never holds third-party secrets. |
| `backend/app/api` | FastAPI | HTTP routes, request validation, per-user authorization. |
| `backend/app/services` | Python | Domain logic: profile, documents, knowledge, discovery, matching, applications, AI, email, accounts. |
| `backend/app/security` | `cryptography`, argon2 | Encryption, secrets, redaction, audit log (Milestones 2 and 10). |
| File storage | Local disk (`storage/`, gitignored) | Uploaded documents under server-generated keys; `FileStorage` interface for S3 later. |
| `backend/app/worker.py` + `services/automation`, `services/reports`, `services/recruitment` | Postgres queue (D3) | Scheduled discovery, matching, AI scoring, draft previews and practice submissions, mailbox sync, daily reports and alerts. |
| PostgreSQL | 17 + pgvector | System of record. Every private row carries `user_id`. |
| Redis | 7 | Unused: the task queue is in Postgres (D3). Kept for possible rate-limit counters (M17). |

## Backend layout

```
backend/app/
├── api/routes/        HTTP endpoints (thin)
├── core/              config, logging, (db, auth deps from M2)
├── models/            SQLAlchemy models (M2)
├── services/
│   ├── ai/            base.py contract · providers/<name>/ · router/ · validation/ · tasks/
│   ├── discovery/     base.py contract · adapters per source
│   ├── matching/      deterministic eligibility + AI scoring
│   ├── applications/  Playwright agent, ATS adapters, field mapping
│   ├── knowledge/     markdown store + retrieval
│   ├── accounts/      career-portal account detection/registration
│   ├── credentials/   vault service (the only code that decrypts)
│   ├── authentication/ portal login adapters per ATS
│   ├── email/         base.py · providers/{gmail,outlook} · verification/ · recruitment/
│   ├── browser_sessions/ isolated per-user Playwright contexts
│   └── notifications/ daily reports, urgent alerts
├── security/          encryption/ · secrets/ · audit/
└── worker.py          background worker (queue in services/automation)
```

Directories are created when their milestone starts. Interfaces that already exist:
`services/ai/base.py`, `services/discovery/base.py`, `services/email/base.py`.

## Key data flows

**Application (Milestones 8–12):** queue picks an eligible job → ATS adapter detects the
platform → if an account is needed, `accounts` checks the vault / browser session →
deterministic field mapping fills known fields → AI fills ambiguous fields and short
answers using retrieved knowledge snippets only → validator checks grounding →
missing or sensitive items become clarifications (application paused, progress
saved) → submit only in Review (after approval) or Autonomous mode → confirmation
verified → status recorded.

**AI call:** service builds `AIRequest` (trusted instructions + fenced untrusted
context + JSON schema) → router picks primary provider → on rate limit or exhausted
usage it pauses that provider and tries the *authorized* fallback (never
subscription→paid without consent) → output validated against schema → usage logged.

## Runtime topology

| Deployment | Where things run | Works with the PC off? |
|---|---|---|
| Local (MVP) | Everything on the user's Windows PC; Postgres and Redis in Docker | No |
| Hybrid (future) | Hosted API, DB, discovery and scheduler; local worker for Claude Code/Codex CLI and browser tasks | Discovery, reports and API-key AI: yes. Local-CLI AI and browser tasks: queued until the PC is on |
| Hosted (future) | All hosted; AI by per-user API keys only | Yes |
