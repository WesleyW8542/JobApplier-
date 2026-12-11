# Privacy

## What we store, and why
| Data | Purpose | Retention |
|---|---|---|
| Profile, documents, knowledge files | Fill and ground applications | Until the user deletes them |
| Application records and generated answers | Tracking, answer reuse | User-configurable |
| Career portal credentials (encrypted) | Log in on the user's behalf | Until deleted |
| Email OAuth tokens (encrypted) | Verification and recruitment tracking | Until disconnected |
| Recruitment message summaries | Recruitment Inbox | User-configurable |
| Audit log | Security | Kept after vault deletion; contains no secrets |

## What we never store
Mailbox passwords, full mailbox copies, verification codes or links, unrelated personal
email, and inferred sensitive attributes (citizenship, disability, demographics, criminal history).

## What leaves the system
- **AI providers:** only task-relevant snippets (one question + relevant notes + job text).
  Never secrets, transcripts in full, or mailbox content beyond a recruitment snippet.
- **Email reports:** summaries and dashboard links only. Never passwords, codes, cookies or exports.
- **Job sites:** only data the user confirmed for that application.

## User controls
Disconnect email (revokes tokens), delete credentials, delete documents, export data,
delete account (cascades all user rows and files), and set retention windows (M17).
