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

## Controls (implemented ✅ / planned ⏳)
| Control | Status |
|---|---|
| Log redaction filter (passwords, tokens, keys, codes, Bearer headers) | ✅ M1 `core/logging.py` |
| Request IDs; paths logged without query strings; Uvicorn access log off | ✅ M1 |
| Sanitized client request-ID header | ✅ M1 |
| CORS limited to configured origins | ✅ M1 |
| Dry-run default mode | ✅ M1 |
| `.gitignore` for env, uploads, exports, browser state | ✅ M1 |
| argon2id passwords, httpOnly session cookies (hashed tokens), server-side revocation | ✅ M2 |
| CSRF: SameSite=Lax + Origin allowlist on unsafe methods | ✅ M2 |
| Login lockout (per account) + timing-equalized login | ✅ M2 |
| Profile input validation (http(s)-only URLs, bounded lengths and lists) | ✅ M2 |
| Cross-user isolation tests (`tests/test_isolation.py`) | ✅ M2 (extended each milestone) |
| Recent re-authentication for reveal, export and deletion | ✅ M2 mechanism (`RecentAuthDep`) / ⏳ M10 usage |
| Upload validation: content-based type detection, 10 MB cap, PDF and DOCX only, macro, encryption and zip-bomb rejection, server-generated storage names, sanitized display names, `nosniff` downloads | ✅ M3 |
| Knowledge base: paths validated as DB keys (never filesystem paths), per-file and per-user caps, zip import checks declared size before reading, skips `.obsidian/`, never overwrites; FTS queries built from `[a-z0-9]` tokens only; markdown preview renders no raw HTML and no remote images | ✅ M4 |
| Company-specific saved answers never reused for another company | ✅ M4 |
| Encryption of uploaded files at rest | ⏳ M10 (uses vault keys) |
| Users' AI API keys: AES-256-GCM, bound to user + purpose, key outside the DB, write-only API behind recent re-auth, last-4 hint only | ✅ M5 (`core/crypto.py`) |
| AI prompts: untrusted text fenced (closing tags neutralised), security preamble, schema-validated output; usage records hold counts only | ✅ M5 |
| CLI sandbox: empty temp cwd, env allowlist (strips API keys and app secrets), prompt via stdin, no tools, no MCP, no session files, hard timeout | ✅ M5 |
| Fallback consent: off by default; subscription→paid API needs a second explicit opt-in; refusals never fall back | ✅ M5 |
| Job discovery: fixed-host allowlist (users give a board name, never a URL to fetch), names limited to `[A-Za-z0-9._-]`, no redirects, response size caps, timeouts, generic User-Agent; descriptions stored and shown as plain text; external links http(s) only with `noopener noreferrer`; jobs visible only through boards the user follows | ✅ M6 |
| Job matching: AI requests carry minimal labelled candidate facts (no name, contact details, links, work-authorization or sponsorship answers); postings fenced as untrusted; AI strengths must cite supplied facts or are dropped; eligibility never infers personal attributes | ✅ M7 |
| SSRF guard for arbitrary user-supplied URLs (manual job URLs, browser agent) | ⏳ M8 |
| Envelope-encrypted vault, KEK outside DB | ⏳ M10 |
| Credential export/import: password check within 5 minutes, passphrase-encrypted backups (scrypt + AES-256-GCM, bounded KDF cost), explicit opt-in for plaintext CSV, `no-store` responses, per-account audit, nothing stored between preview and import, size and item caps, zip read by exact member name | ✅ M13 |
| Background automation: opt-in per step, daily AI and draft caps, drafts stop at the local preview (no setting can submit), one-click per-user pause without re-auth plus global `AUTOMATION_PAUSED`, handlers re-check the pause between steps, task records hold ids and counts only, crash messages are generic | ✅ M14 |
| Reports and alerts: allow-listed content (no vault, answers, documents, mail, AI text or question text), plain text only, job-board text flattened (control/bidi characters removed), sent only to the account's own address, TLS required for remote SMTP, SMTP password from env only and never logged, delivery errors name the exception type, not the server reply | ✅ M15 |
| OAuth token encryption, revocation on disconnect | ⏳ M11 |
| Sender and domain validation, link allowlists, phishing checks for verification mail | ⏳ M12 |
| Audit log for sensitive actions | ⏳ M10 |
| Per-IP API rate limiting, account deletion, retention settings, password reset | ⏳ M15–M17 |

## Pre-commit checklist (every milestone)
`git status` · `git diff --staged` · search the staged diff for `key|secret|token|password`
and real personal data · confirm no `.env`, uploads, CSVs or browser state are staged.
