# Credential vault (M10, export and import in M13)

Stores the user's **career portal** logins (Workday, Greenhouse, etc.). It needs
reversible encryption because the app must log in later. The app's *own* user passwords
are hashed with argon2id instead, never encrypted.

## Encryption
```mermaid
flowchart LR
  KEK["KEK (key-encryption key)<br/>Windows Credential Manager / secrets manager"] -->|wraps| DEK["Per-user DEK<br/>vault_keys.wrapped_key"]
  DEK -->|AES-256-GCM| CT["career_accounts.credential_ciphertext"]
```
- Library: `cryptography` (AESGCM). 96-bit random nonce per encryption. Associated data binds
  ciphertext to `user_id` + `account_id`, so a row copied to another user fails to decrypt.
- KEK never stored in the DB or in git. Locally it comes from `keyring` (Windows Credential Manager). For other deployments, inject VAULT_MASTER_KEY from a secrets
  manager. Set it before creating credentials. A master key rotation can re-wrap DEKs.
- Only `services/credentials` can decrypt, and only inside an authorized login operation
  or a re-authenticated reveal or export. Its return type is never logged, serialized into
  AI requests, or returned by general APIs.

## Password generation (M10)
`secrets` module (CSPRNG) only, with no LLM involvement. Default length 20+, includes upper,
lower, digit and symbol, adapts to per-site rules (length bounds, allowed symbols),
and is checked to be unique against the user's other vault entries.

## Accounts
- Keyed by **login domain** (e.g. `acme.wd5.myworkdayjobs.com`), not by ATS. Two companies
  on Workday mean two accounts.
- Statuses: `active`, `needs_verification`, `needs_attention` (bad credentials, so we
  stop retrying), and `locked`. Local removal leaves an audit event.
- Deleting from the vault never deletes the account on the company's site.

## Dashboard rules
Create, edit, reveal and remove require authentication within the last five minutes.
Each action creates a `credential_audit` entry. Revealed values clear from the page after 30 seconds.

## Export and import (M13) ✅
Code: `services/credentials/backup.py` (format), `formats.py` (parsers and CSV writers),
`transfer.py` (vault side). Every endpoint needs a password check in the last five minutes,
answers with `Cache-Control: private, no-store`, and writes one audit row per account.
- **Encrypted backup (recommended):** `.jabackup` JSON. scrypt (N=2^17, r=8, p=1, random
  16-byte salt) derives a key from a passphrase of at least 12 characters; AES-256-GCM
  encrypts `{exported_at, accounts:[{company, domain, username, password}]}`. The header
  (format, version, KDF parameters, nonce) is authenticated as associated data. On import
  N must be a power of two between 2^15 and 2^20, so a crafted file can't demand unbounded
  memory. Built and returned in the response; never stored on the server.
- **Password-manager CSV:** Bitwarden's documented header, or generic
  `name,url,username,password,note` (1Password, browsers). The request must carry
  `acknowledge_plaintext: true`. Spreadsheet formulas are neutralised in the name column
  only; usernames and passwords are written exactly so the logins keep working.
- **Import:** JobApplier backups, Bitwarden CSV and unencrypted JSON, 1Password `.1pux` and
  CSV, and browser CSVs (columns matched by name). Encrypted Bitwarden exports are refused
  with instructions. Preview and import are two calls on the same uploaded file: nothing
  from the file is stored between them. Preview masks usernames and marks each entry new,
  duplicate (already saved or repeated in the file) or invalid with a reason (no password,
  no username, no http(s) website, not a login, archived). Import saves the selected new
  entries in one transaction. Limits: 5 MB file, 20 MB unzipped `export.data`, 2,000 items,
  250 saved logins.
