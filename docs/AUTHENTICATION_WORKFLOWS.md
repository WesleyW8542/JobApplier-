# Career portal authentication workflows (M12)

## Practice workflow

Open **Accounts & Credentials → Practice portal**. Authorize creation for a run
to create a synthetic account. The browser reads a registration message from a mock
mailbox and saves encrypted session state. Run it again to reuse the session. The
backend process hosts the mock portal and mailbox in memory. Restarting the backend
resets the synthetic portal, so it may ask for authorization again.

## Planned live workflow
```mermaid
flowchart TD
  A[Open application URL] --> B{Login required?}
  B -- no --> APPLY[Fill application]
  B -- yes --> C{Valid browser session<br/>for this login domain?}
  C -- yes --> APPLY
  C -- no --> D{Vault credential?}
  D -- yes --> E[Log in via ATS adapter]
  E -- ok --> APPLY
  E -- bad password --> F[Mark needs_attention<br/>stop retrying<br/>ask user]
  D -- no --> G{Registration permitted<br/>and enabled by user?}
  G -- no --> H[Clarification: manual account]
  G -- yes --> I[Generate password, register<br/>with confirmed profile]
  I --> J[Email verification task]
  J -- verified --> K[Save credential] --> APPLY
  J -- timeout --> H
  E & I -- CAPTCHA / MFA / ID check --> M[Pause, request manual help]
```

## Adapters
One adapter per platform (`services/authentication/<ats>.py`): Workday, Greenhouse,
Lever, Ashby, iCIMS, Taleo, SmartRecruiters, SuccessFactors, plus a generic adapter for
custom portals. Each declares `requires_account`, `registration_supported`,
password rules, and login and registration selectors. Many Greenhouse, Lever and Ashby
postings need no account at all.

## Rules
- Never create a second account for the same email and domain, and never use accounts to evade limits.
- Existing account without credentials → user-authorized recovery or manual login.
- Never reset a password without the user's explicit authorization.
- Sessions: one Playwright context per user per login domain; storage state encrypted at
  rest (`browser_sessions`). On expiry, pause only that application; others continue.
- All logins are rate-limited per domain, with no retry loops on failure.
