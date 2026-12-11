# Database

PostgreSQL 17 (+ pgvector). SQLAlchemy 2 + Alembic from M2. **Status: design only, no
tables exist yet.**

## Rules
- Every private table has `user_id UUID NOT NULL REFERENCES users ON DELETE CASCADE`
  plus an index. Repositories take `user_id` as a required argument; there is no
  "get by id" without it. Isolation tests cover every repository.
- Primary keys are UUIDv7 (time-ordered). Timestamps are `timestamptz` in UTC.
- Secrets are stored only as ciphertext (`*_ciphertext BYTEA`, plus `key_id`). Never in plain columns.
- `jobs` is the only shared table (public postings). Per-user state lives in `user_jobs`.

## Schema by milestone

| Table | Milestone | Key columns |
|---|---|---|
| `users` | 2 | email (unique), password_hash (argon2id), created_at, deleted_at |
| `sessions` | 2 | user_id, token_hash, expires_at, last_reauth_at (for sensitive operations) |
| `candidate_profiles` | 2 | user_id (unique), contact fields, links, work_authorization*, sponsorship*, preferences JSONB |
| `education`, `experiences`, `projects`, `skills`, `certifications` | 2 | user_id, structured fields, `confirmed bool`, source_document_id |
| `job_preferences` | 2 | user_id, titles[], keywords, excluded, locations, remote_mode, min_score, max_daily |
| `documents` | 3 | user_id, kind (resume/transcript/cover/other), storage_key, sha256, mime, size, version |
| `document_extractions` | 3 | document_id, user_id, extracted JSONB, status (pending/reviewed) |
| `knowledge_files` | 4 | user_id, path, content, updated_at, (embedding vector later) |
| `answer_library` / `answer_versions` | 4 | user_id, category, question_norm, answer, company_scope NULL, version |
| `ai_provider_configs` | 5 | user_id, provider, model, priority, billing_mode, api_key_ciphertext, budgets, fallback_allowed |
| `ai_usage_events` | 5 | user_id, provider, task, tokens_in/out, cost_usd NULL, latency_ms, status |
| `provider_switch_events` | 5 | user_id, from, to, reason, at |
| `jobs` (shared) | 6 | fingerprint (unique), company, title, location, url, posted_at, posted_date_confidence, discovered_at, source refs, status (open/expired) |
| `job_source_refs` | 6 | job_id, source, source_job_id (unique pair) |
| `user_jobs` | 7 | user_id, job_id, match_score, explanation JSONB, eligibility JSONB, state |
| `applications` | 8 | user_id, job_id (unique pair → no duplicate applications), status, mode, idempotency_key, submitted_at, confirmation JSONB |
| `application_events` | 8 | application_id, user_id, type, detail JSONB (redacted), at |
| `generated_responses` | 9 | application_id, user_id, question, answer, sources JSONB, grounding JSONB, provider, created_at |
| `clarifications` | 9 | user_id, application_id, question_norm, options, reason, suggested, reusable, status |
| `vault_keys` | 10 | user_id, wrapped_dek, kek_id, created_at, rotated_at |
| `career_accounts` | 10 | user_id, company, ats, portal_url, login_domain, username, email, password_ciphertext, verification_status, status, last_login_at, last_submission_at, notes |
| `audit_log` | 10 | user_id, actor, action, target, ip, at (no secret values ever) |
| `email_connections` | 11 | user_id, provider, address, scopes[], token_ciphertext, is_primary, verification_enabled, tracking_enabled, status |
| `browser_sessions` | 12 | user_id, career_account_id, storage_state_ciphertext, expires_at, status |
| `verification_tasks` | 12 | user_id, career_account_id, expected_sender_domain, started_at, expires_at, attempts, status (code/link never stored) |
| `task_runs` | 14 | user_id, kind, idempotency_key (unique), state, attempts, last_error, scheduled_for |
| `notification_settings`, `reports` | 15 | user_id, delivery time and time zone; report summary JSONB, sent_at |
| `recruitment_messages` | 16 | user_id, email_connection_id, provider_message_id (unique per connection), category, company, application_id NULL, deadlines JSONB, actions, reviewed, web_link |

\* Sensitive answers are stored only when the user explicitly confirms them; they are never inferred.
