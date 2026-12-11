# Credential vault (design; built in M10, export and import in M13)

Stores the user's **career portal** logins (Workday, Greenhouse, etc.). It needs
reversible encryption because the app must log in later. The app's *own* user passwords
are hashed with argon2id instead, never encrypted.

## Encryption
```mermaid
flowchart LR
  KEK["KEK (key-encryption key)<br/>Windows Credential Manager / secrets manager"] -->|wraps| DEK["Per-user DEK<br/>vault_keys.wrapped_dek"]
  DEK -->|AES-256-GCM| CT["career_accounts.password_ciphertext"]
```
- Library: `cryptography` (AESGCM). 96-bit random nonce per encryption; the AAD binds
  ciphertext to `user_id` + `account_id`, so a row copied to another user fails to decrypt.
- KEK never stored in the DB or in git. Locally it comes from `keyring` (Windows Credential
  Manager); hosted, from a secrets manager. Rotation re-wraps DEKs without
  re-encrypting every credential.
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
  stop retrying), `locked`, `deleted_locally`.
- Deleting from the vault never deletes the account on the company's site.

## Dashboard rules
Masked by default. Reveal, copy and export require re-authentication within the last 5
minutes. Every reveal, export, edit and delete is written to `audit_log` (never the value).

## Export and import (M13)
- **Encrypted backup (recommended):** JSON → encrypted with a key derived from a user-chosen
  passphrase (scrypt or Argon2id KDF + AES-GCM). Streamed, never stored server-side.
- **Password-manager CSV:** explicit warning + confirmation + re-auth. Columns: name,
  company, url, username, email, password, notes. Generated on demand, never emailed.
- **Import:** encrypted backups, Bitwarden and 1Password CSV/JSON. Temp files are deleted
  in a `finally` block.
