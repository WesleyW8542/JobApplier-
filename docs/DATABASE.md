# Database

PostgreSQL 17 (+ pgvector). SQLAlchemy 2 + Alembic (`backend/migrations`).
**Implemented:** `users`, `sessions`, `candidate_profiles`, `education`, `experiences`,
`projects` (M2); `documents` (M3); `knowledge_files`, `knowledge_chunks`,
`answers`, `answer_versions` (M4); `ai_provider_configs`, `ai_settings`, `ai_usage_events`,
`provider_switch_events` (M5). Everything else below is design.

## Rules
- Every private table has `user_id UUID NOT NULL REFERENCES users ON DELETE CASCADE`
  plus an index. Repositories take `user_id` as a required argument; there is no
  "get by id" without it. Isolation tests cover every repository.
- Primary keys are UUIDs (v4 today; v7 when Python's stdlib supports it). Timestamps are `timestamptz` in UTC.
- Secrets are stored only as ciphertext (`*_ciphertext BYTEA`, plus `key_id`). Never in plain columns.
- `jobs` is the only shared table (public postings). Per-user state about a job lives in `job_matches`.

## Schema by milestone

| Table | Milestone | Key columns |
|---|---|---|
| `users` | 2 ✅ | email (unique, normalized), password_hash (argon2id), failed_login_count, locked_until |
| `sessions` | 2 ✅ | user_id, token_hash (SHA-256 of cookie token), expires_at, last_reauth_at |
| `candidate_profiles` | 2 ✅ | user_id (unique), contact, links, work_authorization*, requires_sponsorship*, skills[], certifications[], languages[], preferred_locations[], employment_types[], salary, min_hourly_pay (numeric, USD/hour, null = none; post-M17), availability |
| `education`, `experiences`, `projects` | 2 ✅ | user_id, position (order), structured fields; dates as YYYY-MM |
| `documents` | 3 ✅ | user_id, kind, label, is_default, filename (display), content_type, size_bytes, sha256 (unique per user), storage_key, parse_status, text_content, extraction JSONB, extraction_status |
| `knowledge_files` | 4 ✅ | user_id, path (unique per user), content (≤100k chars) |
| `knowledge_chunks` | 4 ✅ | user_id, file_id (cascade), position, heading trail, content, `search` TSVECTOR (generated, GIN; heading weight A, body B); embedding later |
| `answers` / `answer_versions` | 4 ✅ | user_id, question, category, company NULL (= reusable anywhere), answer, version, `search` TSVECTOR on question; versions append-only |
| `ai_provider_configs` | 5 ✅ | user_id, provider (unique per user), enabled, priority, model, api_key_ciphertext + key_id + hint (last 4), daily_request_limit, monthly_token_limit, last_status |
| `ai_settings` | 5 ✅ | user_id (unique), allow_fallback, allow_paid_fallback (both default false) |
| `ai_usage_events` | 5 ✅ | user_id, provider, model, task, billing_mode, status, input/output tokens, reported_cost_usd NULL, latency_ms; never prompts or outputs |
| `provider_switch_events` | 5 ✅ | user_id, task, from_provider, to_provider, reason |
| `jobs` (shared, no user_id) | 6 ✅ | fingerprint (unique), company, title, location, remote, employment_type, description (plain text), application_url, posted_at, posted_date_confidence, deadline, salary_text, status (open/closed), first_seen_at, last_seen_at, closed_at, description_status (fetched/unavailable/closed/retry, M19), description_fetched_at |
| `job_source_refs` (shared) | 6 ✅ | job_id (cascade), source, board, source_job_id (unique triple), url, active, last_seen_at |
| `job_sources` | 6 ✅ | user_id, kind, identifier (unique per user), label, enabled, last_fetched_at, last_status, last_error, job_count |
| `job_preferences` | 6 ✅ | user_id (unique), keywords[], exclude_keywords[], locations[], remote_ok, employment_types[], max_age_days, min_score (recommendation threshold, M7), countries[], target_seasons[], interests[], internships_only, max_experience_years, apply_min_score (75), review_min_score (55), apply_within_days (14) (screening, M19) |
| `job_matches` | 7 ✅ | user_id, job_id (unique pair, cascade), eligibility_status, eligibility JSONB, rules_score, rules_detail JSONB, inputs_hash, ai_score, ai_explanation JSONB (grounded), ai_provider, ai_model, ai_inputs_hash, ai_scored_at, score (shown), state (new/saved/dismissed) |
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
| `automation_settings` | 14 ✅ | user_id (unique), enabled, paused, paused_at, discovery_interval_minutes, auto_ai_score, ai_daily_limit, prepare_drafts, drafts_daily_limit, next_discovery_at |
| `task_runs` | 14 ✅ | user_id, kind, idempotency_key (unique), state (queued/running/succeeded/failed/cancelled), attempts, max_attempts, scheduled_for, started_at, finished_at, lease_expires_at, payload JSONB (ids only), result JSONB (counts and ids), last_error (safe text); index (state, scheduled_for) for claiming |
| `worker_heartbeats` (shared) | 14 ✅ | worker_id, started_at, seen_at; no user data |
| `notification_settings` | 15 ✅ | user_id (unique), daily_report, report_hour, timezone (IANA), email_delivery, urgent_alerts, next_report_at, last_alert_check_at |
| `reports` | 15 ✅ | user_id, kind (daily/urgent), report_key (unique), period_start/end, subject, body_text (plain text), content JSONB (allow-listed counts, titles, companies), delivery (outbox/sent/failed), sent_at, delivery_error, read_at |
| `recruitment_messages` | 16 ✅ | user_id, connection_id (cascade with the mailbox), provider_message_id (unique per connection), sender, sender_domain, subject (cleaned), snippet (≤300 chars), received_at, category, confidence, company, application_id NULL (set null), deadlines JSONB, suspicious, flags JSONB, web_link (provider host only), status_applied, reviewed; no message bodies |

\* Sensitive answers are stored only when the user explicitly confirms them; they are never inferred.

### Columns added in Milestones 16–17
- `email_connections`: tracking_enabled (default false), last_synced_at, last_sync_error.
- `applications`:
  - recruitment_status (applied/assessment/interview/offer/rejected) and recruitment_updated_at;
  - submitted_at, submitted_by (user/automation), submission_target (practice) and
    confirmation_ref.
- `automation_settings`: operating_mode (dry_run/review/autonomous), submissions_daily_limit,
  mode_changed_at.

### Columns added for live employer forms
- `applications`: ats_kind, status_detail, action_reason, form_summary (JSONB of
  label, answer and source) and live_preview_signature.
- `job_matches`: relevance (band: relevant/review/not_relevant), relevance_reason, relevance_score (0–100), relevance_by (rules/ai), relevance_inputs (M19). Eligibility checks may carry an `excerpt` from the posting.
- `automation_settings`: live_autonomous_approved (default false).

### Columns added in Milestone 20
- `applications`: posting_key (system, company board and posting or requisition id;
  unique per user when set, so one posting gets one application) and confirmation_evidence
  (the employer's confirmation text, a confirmation email, or the user's word).
- `applications.status` gains filling, confirming and submission_unverified. Transitions
  are defined in `app/services/applications/states.py`; every change adds an
  `application_events` row.
