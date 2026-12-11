# Progress

**Current milestone:** 5, AI providers: complete, awaiting owner review and commit.
**Next:** 6, Job discovery (Greenhouse, Lever, Ashby, public lists; normalization, dedup).

## Done
### Milestone 1: Foundation (commit `af0b799`)
FastAPI and Next.js skeletons, redacted JSON logging, core contracts (AI, job sources, email),
docs, Docker Compose.

### Milestone 2: Auth & profiles (commit `ee86d47`)
- SQLAlchemy 2 models + Alembic migration: `users`, `sessions`, `candidate_profiles`,
  `education`, `experiences`, `projects` (all private tables: `user_id` FK, index, cascade)
- Auth API: register, login (lockout + timing equalization), logout (server-side revocation),
  `me`, re-auth for sensitive operations; httpOnly session cookie; Origin-based CSRF check
- Profile API (`GET`/`PUT /api/profile`), session-scoped, with validation (URLs http(s) only,
  YYYY-MM dates, bounded lists, blank → "not answered")
- Frontend: login and register pages, auth gate (`proxy.ts` + `AuthProvider`), user menu and sign
  out, full Candidate Profile editor; `/api` rewritten same-origin to FastAPI
- System status now reports real database health

### Milestone 3: Documents (commit `b01fe55`)
- `documents` table + migration; local file storage (`storage/<user_id>/`, gitignored)
- Upload API with content-based type detection (PDF and DOCX), 10 MB cap, macro, encryption and
  zip-bomb rejection, per-user duplicate detection, filename sanitization
- Text extraction (pypdf, python-docx) and deterministic suggestions with source lines:
  name, email, phone, LinkedIn, GitHub, website, skills (curated dictionary), education, GPA
- Review flow: approve or edit each suggestion → merged into the profile without overwriting
- Documents page: drag-and-drop upload, list, open, rename, default per type, replace, delete

### Milestone 4: Knowledge base (commit `7685431`)
- `knowledge_files`, `knowledge_chunks`, `answers`, `answer_versions` + migration
- Markdown file CRUD with folder-style paths; files re-chunked by heading on every save
- Import a zipped folder or Obsidian vault (.md only, `.obsidian/` skipped, never overwrites);
  starter templates; synthetic example vault in `examples/knowledge-base/`
- Retrieval v1 (D17): Postgres full-text search, ranked chunks with file + heading source and
  highlighted snippets (`GET /api/knowledge/search`)
- Answer library: categories, company-specific answers, append-only versions with restore,
  `GET /api/answers/suggest` that never offers another company's answers
- Knowledge Base page: file tree, markdown editor with live preview, import, templates,
  search tab, answer library tab with reuse tester

### Milestone 5: AI providers
- Adapters: Claude Code CLI, Codex CLI (user's own plan, sandboxed), Anthropic, OpenAI and
  Gemini APIs (official SDKs, user's own key), Ollama local models; fake provider for tests
- Router: user-ordered providers, consent-gated fallback (plan → paid API needs a second
  opt-in), one retry for invalid output/timeouts, schema re-validation, daily request and
  monthly token limits, usage and switch records
- API keys encrypted (AES-256-GCM, bound to user) and write-only behind password re-check
- AI Providers page: order, enable, models (from the connection check), keys, limits,
  fallback consent, a test request, usage and switch history; reusable re-auth dialog

## Test status
Backend: 152 passing (AI adapters 18, AI router 14, AI API 9, crypto/prompting 4,
isolation 10, knowledge 29, answers 6, documents 15, extraction 10, auth 12, profile 6, plus M1),
ruff clean. Tests run
against `jobapplier_test`, built via the real migrations. Frontend: lint, typecheck and build
passing. End-to-end auth and profile flow verified through the Next.js proxy (M2), and
document upload, extract, apply and download against a live backend (M3), and vault import,
search and answer suggestions against a live backend with the example vault (M4), and AI
provider setup, checks, test request and key handling against a live backend (M5; no real
AI calls: no CLI or Ollama on the dev box, and no real key used).

## Known issues / limitations
- No browser-level (Playwright) UI tests yet; UI was verified by build and HTTP checks.
- No password reset or email verification for our own accounts yet (needs email sending, M15).
- Lockout is per account (a known email can be locked out temporarily); per-IP limits come in M17.
- Header "Dry run" badge is static until per-user modes (M14).
- Job targeting preferences (titles, keywords, thresholds) are deferred to M6 and M7.
- Extraction is heuristic: experience and projects aren't extracted yet (M5 AI); scanned PDFs have
  no OCR; "University, City" without a state keeps the city in the school name.
- Uploaded files aren't encrypted at rest yet (M10); parsing runs inside the request (M14 queue).
- Retrieval is keyword-based: synonyms don't match and single-letter terms ("C") are ignored;
  embeddings come later (D17). Knowledge notes are stored unencrypted, like the profile.
- The answer library is filled manually for now; confirmed answers flow in from M9.
- AI adapters are verified against mocks and a fake CLI, not live services: run a test request
  with your own provider to confirm. Plan usage for Claude Code/Codex isn't reported.
- AI calls run inside the HTTP request for now; long tasks move to the queue in M14.
