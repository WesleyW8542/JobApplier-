# Security model

Security is a core requirement: the app holds resumes, transcripts, OAuth tokens and
third-party passwords. Detail docs: `CREDENTIAL_VAULT.md`, `EMAIL_INTEGRATION.md`,
`AUTHENTICATION_WORKFLOWS.md`, `PRIVACY.md`.

## Non-negotiables
1. **AI never sees secrets.** No passwords, OAuth or API tokens, cookies, or verification codes in any
   `AIRequest`, and never whole mailboxes or knowledge bases. Only task-relevant snippets.
2. **Deterministic code acts.** AI output is structured data validated against a schema,
   never commands that get executed. AI output cannot trigger submission, credential use or email actions by itself.
3. **External content is untrusted.** Job posts, ATS pages and emails are data. They travel in
   `untrusted_context`, fenced, and instructions inside them are ignored.
4. **Per-user isolation everywhere.** DB rows, files, vault keys, browser contexts, AI
   provider credentials, queue tasks. Every endpoint authorizes by the session user.
5. **No bypassing protections.** CAPTCHA, MFA, identity checks, anti-bot measures or rate
   limits mean the agent pauses and asks for manual help.
6. **Nothing secret in logs, errors, analytics, emails or git.**

## Controls (implemented ✅ / not implemented ❌)
| Control | Status |
|---|---|
| Log redaction filter (passwords, tokens, keys, codes, Bearer headers) | ✅ M1 `core/logging.py` |
| Request IDs; paths logged without query strings; Uvicorn access log off | ✅ M1 |
| Sanitized client request-ID header | ✅ M1 |
| CORS limited to configured origins | ✅ M1 |
| Dry-run default mode; Review/Autonomous practice-only and two-key (D31) | ✅ M1 / M17 |
| `.gitignore` for env, uploads, exports, browser state | ✅ M1 |
| argon2id passwords, httpOnly session cookies (hashed tokens), server-side revocation | ✅ M2 |
| CSRF: SameSite=Lax + Origin allowlist on unsafe methods | ✅ M2 |
| Login lockout (per account) + timing-equalized login | ✅ M2 |
| Profile input validation (http(s)-only URLs, bounded lengths and lists) | ✅ M2 |
| Cross-user isolation tests (`tests/test_isolation.py`) | ✅ M2 (extended each milestone) |
| AI "Log in" runs only the official CLI sign-in (local-only, allowlisted env, output never read, one at a time, 10-min kill); Disconnect never logs the CLI out (D36) | ✅ post-M17 |
| Recent re-authentication for reveal, export and mode changes. Approving a reviewed preview needs a signed-in session and an in-app confirmation | ✅ M2 mechanism (`RecentAuthDep`), used from M10 |
| Upload validation: content-based type detection, 10 MB cap, PDF and DOCX only, macro, encryption and zip-bomb rejection, server-generated storage names, sanitized display names, `nosniff` downloads | ✅ M3 |
| Knowledge base: paths validated as DB keys (never filesystem paths), per-file and per-user caps, zip import checks declared size before reading, skips `.obsidian/`, never overwrites; FTS queries built from `[a-z0-9]` tokens only; markdown preview renders no raw HTML and no remote images | ✅ M4 |
| Company-specific saved answers never reused for another company | ✅ M4 |
| Encryption of uploaded files at rest | ❌ Not implemented: files sit in `storage/` with OS permissions only (see Known gaps) |
| Users' AI API keys: AES-256-GCM, bound to user + purpose, key outside the DB, write-only API behind recent re-auth, last-4 hint only | ✅ M5 (`core/crypto.py`) |
| AI prompts: untrusted text fenced (closing tags neutralised), security preamble, schema-validated output; usage records hold counts only | ✅ M5 |
| CLI sandbox: empty temp cwd, env allowlist (strips API keys and app secrets), prompt via stdin, no tools, no MCP, no session files, hard timeout | ✅ M5 |
| Fallback consent: off by default; subscription→paid API needs a second explicit opt-in; refusals never fall back | ✅ M5 |
| Job discovery: fixed-host allowlist (users give a board name, never a URL to fetch), names limited to `[A-Za-z0-9._-]`, no redirects, response size caps, timeouts, generic User-Agent; descriptions stored and shown as plain text; external links http(s) only with `noopener noreferrer`; jobs visible only through boards the user follows | ✅ M6 |
| Job matching: AI requests carry minimal labelled candidate facts (no name, contact details, links, work-authorization or sponsorship answers); postings fenced as untrusted; AI strengths must cite supplied facts or are dropped; eligibility never infers personal attributes | ✅ M7 |
| SSRF: no feature fetches a user-supplied URL; boards are fixed hosts (M6); the browser only loads trusted in-memory pages and aborts every other request (M8, M12) | ✅ by design |
| Envelope-encrypted vault, KEK outside DB (Credential Manager or env, D24) | ✅ M10 |
| Credential export/import: password check within 5 minutes, passphrase-encrypted backups (scrypt + AES-256-GCM, bounded KDF cost), explicit opt-in for plaintext CSV, `no-store` responses, per-account audit, nothing stored between preview and import, size and item caps, zip read by exact member name | ✅ M13 |
| Background automation: opt-in per step, daily AI and draft caps, drafts stop at the local preview (no setting can submit), one-click per-user pause without re-auth plus global `AUTOMATION_PAUSED`, handlers re-check the pause between steps, task records hold ids and counts only, crash messages are generic | ✅ M14 |
| Reports and alerts: allow-listed content (no vault, answers, documents, mail, AI text or question text), plain text only, job-board text flattened (control/bidi characters removed), sent only to the account's own address, TLS required for remote SMTP, SMTP password from env only and never logged, delivery errors name the exception type, not the server reply | ✅ M15 |
| OAuth token encryption via the vault; Gmail revocation on disconnect (Microsoft has no revocation endpoint; tokens deleted) | ✅ M11 |
| Verification mail: one expected sender, recipient, subject and time window (practice mailbox) | ✅ M12 |
| Recruitment mail: opt-in per mailbox, keyword-scoped reads, bodies never stored or sent to AI, rules-based scam flags (payments, sensitive data, passwords, chat-app interviews), suspicious mail never changes an application, links limited to the provider's own hosts | ✅ M16 |
| Audit log for vault actions (no secret values) | ✅ M10 |
| Per-IP limits on login and registration; X-Forwarded-For trusted only from the loopback proxy | ✅ M17 |
| Security headers (nosniff, frame DENY, no-referrer, COOP) and `no-store` on API responses | ✅ M17 |
| Account deletion (password + typed email; cascades every table; files and Gmail grants removed) | ✅ M17 |
| Route sweep: every non-public API route rejects unauthenticated requests (test) | ✅ M17 |
| Live employer forms: off by default (`EMPLOYER_SUBMISSION`); detected system and host must match before filling; previews block write requests; submissions write only to the employer system, upload storage and CAPTCHA providers; reviewed form signature rechecked before Submit; separate Autonomous live opt-in; security checks, CAPTCHAs, verification and sign-in hand off to the user; job-page questions aimed at AI are skipped | ✅ post-M17 |
| Employer-site accounts: one vault-stored shared password per user (OS random, never AI-generated), shown only on Accounts behind re-auth, never emailed; verification mail limited to the employer domain or known hiring systems, links only to that domain, codes never logged or sent to AI; runs confined to the employer's domains | ✅ post-M17 |
| Password reset, email verification for JobApplier accounts, retention settings | ❌ Not implemented |

## Known gaps (Milestone 17 review)
- **Files at rest:** uploaded documents aren't encrypted at rest. The vault, mailbox tokens,
  portal sessions and AI keys are.
- **Account recovery:** there's no password reset or email verification for JobApplier
  accounts. A forgotten password means a new account.
- **Rate limits:** in memory and per process; a hosted deployment needs a shared store.
- **Screenshots:** they can show profile details. They're stored in the database like the
  profile and served `no-store`.
- **Dependency audit:** not automated. Run `pip-audit` and `npm audit` before releases.
- **Live portals and mail:** no live employer form was submitted during development.
  Greenhouse, Lever and Ashby are tested against local copies of their forms. Live
  Workday is manual.

## Pre-commit checklist (every milestone)
`git status` · `git diff --staged` · search the staged diff for `key|secret|token|password`
and real personal data · confirm no `.env`, uploads, CSVs or browser state are staged.
