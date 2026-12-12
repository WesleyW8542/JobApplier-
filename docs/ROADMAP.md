# Roadmap

Every milestone ends with tests, a docs update, a completion report and a **stop for
the owner's review and commit**. Nothing is committed or pushed by an agent.
Spec sections 30–45 (accounts, email, vault) are inserted as M10–M13 and M16, after
dry-run automation exists and **before** autonomous submission is enabled (M17).

| # | Milestone | Key deliverables | Suggested commit |
|---|---|---|---|
| 1 | Project foundation ✅ | Repo layout, FastAPI and Next.js skeletons, core interfaces, docs, compose | `chore: initialize project architecture` |
| 2 | Auth & profiles ✅ | DB models + Alembic, user auth (D2), candidate profile CRUD, isolation tests | `feat: implement candidate profile management` |
| 3 | Documents ✅ | Upload with validation, pypdf/python-docx parsing (D14), extraction review UI | `feat: add resume and transcript parsing` |
| 4 | Knowledge base ✅ | Markdown CRUD, Obsidian import, keyword retrieval, answer library | `feat: implement markdown knowledge retrieval` |
| 5 | AI providers ✅ | Router, fallback, budgets; Claude Code, Codex, OpenAI, Anthropic, Gemini adapters; settings page | `feat: add interchangeable AI provider architecture` (+ one per provider) |
| 6 | Job discovery ✅ | Greenhouse/Lever/Ashby/GitHub-list adapters, normalization, dedup, Jobs page | `feat: integrate job discovery adapters` |
| 7 | Job matching ✅ | Deterministic eligibility, AI scoring, explanations, thresholds | `feat: implement intelligent job matching` |
| 8 | Application automation ✅ | Playwright, local mock ATS sites, field mapping, uploads, multi-step, dry run | `feat: implement browser application automation` |
| 9 | Answers & clarifications ✅ | Grounded generation + validation, clarification inbox, resume flow | `feat: add clarification and application resumption` |
| 10 | Credential management ✅ | Password generator, encrypted vault, Accounts & Credentials page, manual accounts, isolation tests | `feat: implement encrypted credential vault` |
| 11 | Email integration ✅ | Provider interface, Gmail OAuth, Outlook OAuth, token storage, Email Connections page, mock mailbox tests | `feat: integrate Gmail OAuth authentication` · `feat: add Outlook email integration` |
| 12 | Portal registration & login ✅ | Account detection, ATS auth adapters, registration, email verification, saved-credential login, persistent browser sessions, mock portals | `feat: implement career portal account registration` · `feat: add email address verification workflow` · `feat: implement persistent browser sessions` |
| 13 | Credential export/import ✅ | Encrypted backup, password-manager CSV, Bitwarden/1Password import, re-auth gates | `feat: add secure credential export and import` |
| 14 | Background automation ✅ | Durable queue (D3), schedules, retries, crash recovery, emergency pause | `feat: implement scheduled job processing` |
| 15 | Email reporting ✅ | Daily report, urgent clarification alerts, outcomes and AI usage | `feat: add daily email reporting` |
| 16 | Recruitment email monitoring ✅ | Classification, application matching, status updates, deadlines, Recruitment Inbox, report extension | `feat: implement recruitment email tracking` |
| 17 | Production readiness ✅ | Security review, isolation and E2E suites, accessibility, deployment docs, README; enable Review and Autonomous modes | `test: verify multi-user data isolation` · `docs: document deployment and architecture` |

Dependencies: 12 needs 8 + 10 + 11. 16 needs 11 + 15. Autonomous submission is gated
behind 17.

## Phase 2: autonomous internship agent (M18–M27)

From the upgrade brief. Root causes and evidence: [AUDIT.md](AUDIT.md). Same rule: each
milestone ends with tests, docs, a report and a stop for the owner's review and commit.
No live application is submitted during development without explicit authorization.

| # | Milestone | Key deliverables | Suggested commit |
|---|---|---|---|
| 18 | Codebase audit ✅ | AUDIT.md with measured root causes, this roadmap | `docs: audit autonomous application limits` |
| 19 | Eligibility screening ✅ | Fetch descriptions for shortlisted roles (Greenhouse, Lever, Ashby, SmartRecruiters, Workday, Oracle public JSON); deterministic requirement extraction (degree level, graduation window, major, years of experience, dates, location, work authorization, accepting applications); hard rejection of PhD-only, graduate-only and incompatible roles; 0–100 relevance with configurable 75/55 thresholds; stored decision, excerpts and reasons; target season and interests in settings | `feat: screen internships on full job descriptions` |
| 20 | Application state machine ✅ | Explicit states (discovered → … → submitted / submission unverified / action required / failed), transitions enforced in one place, requisition-ID and canonical-URL duplicate checks, never retry an uncertain submit | `feat: add an application state machine` |
| 21 | Browser automation overhaul | Forms inside iframes and new tabs, bounded retries with alternative locators, date pickers, delayed typeahead options, conditional questions, page-level validation errors, longer budgets for heavy sites | `feat: harden browser automation` |
| 22 | Platform adapters | iCIMS, SmartRecruiters and Oracle Recruiting adapters with practice copies; Workday hardening | `feat: add iCIMS, SmartRecruiters and Oracle adapters` |
| 23 | General browser agent | For unfamiliar sites: accessibility snapshot → AI proposes one bounded action → deterministic execution → check; page text fenced as untrusted; screenshots only as a last resort | `feat: add a general-purpose browser agent` |
| 24 | Autonomous operating modes | Draft / Supervised / Autonomous with a pre-authorized scope (min score, role types, locations, industries, daily cap) replacing the fixed three-system list; routine choice questions answered from the profile; automatic resume after answers; action-required queue; cancel and emergency stop | `feat: scope-based autonomous applications` |
| 25 | Accounts and credentials | Existing-account detection per portal, account reuse, recovery queue, OS credential-manager option | `feat: reuse and recover career portal accounts` |
| 26 | Dashboard and analytics | Discovered / eligible / rejected / submitted / attention / failed counts, rejection reasons, scores, AI usage and cost, confirmation evidence, unified action-required inbox, filters and search | `feat: add application analytics dashboard` |
| 27 | End-to-end testing and metrics | Practice sites for PhD-only, graduation mismatch, unrelated roles, dynamic fields, custom dropdowns, crashes, uncertain submits and prompt injection; screening accuracy, completion rate, verified-submission rate, intervention rate | `test: end-to-end autonomous application suite` |
