# Email integration (M11, verification M12, recruitment M16)

Connect via official OAuth. Setup instructions are in [EMAIL_SETUP.md](EMAIL_SETUP.md).

## Providers
| Provider | API | Scopes (minimum) | Approval notes |
|---|---|---|---|
| Gmail | Gmail API | `gmail.readonly` | Restricted scope: a public app needs Google verification + annual CASA assessment. Personal use: keep the OAuth app in *Testing* and add yourself as test user (7-day refresh tokens, so re-connect weekly). |
| Outlook / Hotmail | Microsoft Graph | `Mail.Read`, `offline_access`, `User.Read` | Multi-tenant + personal accounts (`common`). Publisher verification recommended before public release. |

`gmail.metadata` is not enough because verification codes live in message bodies.

## Data handling
- Tokens are encrypted with the vault scheme (`email_connections.token_ciphertext`).
  Gmail disconnect attempts provider revocation, then deletes the tokens. Outlook disconnect deletes the local tokens.
- Queries are narrow: sender domain + time window + recipient. We never sync whole mailboxes.
- Bodies are untrusted. They are parsed deterministically (regex and HTML parsing), never obeyed.
  Only minimal recruitment snippets may go to AI for classification, and never verification mail.
- Stored for recruitment tracking: category, company, dates, actions, deep link. No full bodies.

## Registration verification

The local practice portal uses a synthetic inbox to test one-time signup codes. A connected
Gmail or Outlook inbox currently supports recruitment tracking. Real employer verification
requires configuring a specific supported portal and authorization for account creation.

### Requirements for a real portal
1. Registration creates a `verification_task` (expected sender domain, recipient, start time, expiry).
2. Poll with bounded backoff until expiry.
3. Accept a message only if the sender domain matches the portal's domain allowlist, the recipient
   matches, it was received after registration started, and it is not already consumed (dedup by message ID).
4. Extract the code or link deterministically. The link host must match the portal domain (no redirects
   to other hosts), over HTTPS only.
5. Use it immediately, in memory only. Never written to the DB, logs or AI context.
6. On expiry, mismatch or ambiguity: manual verification fallback (clarification item).

MFA codes, login alerts and "is this you?" challenges are **not** treated as registration
verification. They pause the workflow for the user.
