# Audit: why autonomous applications stall (Milestone 18)

Date: 2026-12-11. Scope: the whole pipeline, from discovery and screening through browser
automation, autonomy gates and the UI. Evidence comes from the code and from aggregate
counts in a real local database: no names, companies or answers are recorded here.

## Summary

The platform is a working *preview-and-review* tool. Autonomy fails for five structural
reasons, in order of impact:

1. **Screening never sees a job description.** Every source is a GitHub list, so the
   0-of-4,722 stored jobs have a description. Eligibility and relevance run on titles
   alone. That is why PhD, Master's and unrelated roles get through.
2. **Too few postings qualify, so automation idles.** Drafting needs a verified posting
   date in the last 24 hours *and* a keyword title, out of thousands of open roles.
3. **Only three systems may submit on their own.** Autonomous mode sends only on
   Greenhouse, Lever and Ashby, about 28% of open roles. Workday alone is 30%, and every
   other site waits for a click.
4. **Custom career sites run on brittle heuristics.** The general `Site` adapter is regex
   plus DOM heuristics, with no AI reasoning, no iframe support and no recovery. 7 of 13
   recent attempts failed outright.
5. **Many ordinary questions block on the user.** Any multiple-choice or unanswered
   question becomes a clarification. Answered applications aren't resumed automatically,
   and with no AI provider available nothing is drafted.

## Measured state (local database)

| Metric | Value |
|---|---|
| Jobs stored / open | 4,722 / 4,639 |
| Jobs with a description (>200 chars) | **0** |
| Sources | 3, all GitHub lists (Simplify, Jobright, Internship Radar) |
| Open jobs whose title or text mentions PhD, Master's or graduate students | 130 |
| …of those, rated "eligible" | 16 (e.g. "… Intern - Masters", "… Postdoctoral Researcher") |
| Matches: eligible / needs review / ineligible | 4,434 / 107 / 181 |
| Open roles with a verified posting date | 4,078 |
| Recent applications | 13: 7 preview failed, 4 waiting on answers, 2 action needed, 0 submitted |
| Application systems of those 13 | all custom employer sites |

Apply-link systems among open roles (top): Workday 1,390 · Greenhouse 663 · Ashby 431 ·
Oracle 253 · Lever 183 · iCIMS 144 · SmartRecruiters 116 · company sites (Meta, TikTok,
Microsoft, Amazon, Tesla and others) ~600 · job-board links (Jobright) 92.

Failure messages among the 13: "Couldn't find an Apply button" (4) · "didn't respond in
time" (2) · "kept changing pages" (1) · "sign-in page didn't lead to the form" (1) ·
"account page asks for something JobApplier can't fill" (1) · "questions only you can
answer" (4).

## Root causes by area

### 1. Discovery and screening (`services/discovery`, `services/matching`)

- **Title-only data.** List adapters store title, company, location and link. No adapter
  fetches the posting itself, although Greenhouse, Lever, Ashby, SmartRecruiters, Workday
  (`/wday/cxs/...`) and Oracle Recruiting (`hcmRestApi`) all publish job JSON.
- **Weak mandatory checks.** In `rules.eligibility`, a PhD mention is only `review`, never
  `fail`. "Master's", "MS/PhD", "graduate student" and "postdoctoral" aren't checked at
  all. A graduation-year mismatch is `review`. Degree level, major, years of experience,
  internship dates and accepting-applications status aren't extracted.
- **No location limit by default.** With no locations set, roles in any country pass.
  Current drafts include Canada-only roles.
- **Scoring isn't the gate.** Drafting uses title keywords OR the relevance check (added
  recently). The 0–100 score only sorts the queue. There are no 75/55 thresholds and no
  review queue between them.
- **Relevance runs on titles.** With no description and no AI available, the rules
  fallback sees a title and nothing else.

### 2. Autonomy gates (`services/automation`, `applications/ats/targets.py`)

- `AUTONOMOUS_KINDS = {greenhouse, lever, ashby}`. Anything else stops at a preview, even
  in Autonomous mode.
- The 24-hour freshness window (`_recommended`, `_fresh`) discards most eligible open
  roles. It was meant to avoid applying to stale postings, but a closed posting is
  already detected by `status`.
- Daily caps of 3 sends and 20 drafts are reasonable safety limits, but no other scope
  limits exist yet (industries, role types, minimum score).
- `_draft_answers` skips every question that has options. Applications that reach
  `ready_to_resume` are never re-run by the worker, so they wait for a click.
- AI availability: one provider has exhausted its usage and the other is disabled, so AI
  steps fall back or do nothing. The router has one model per provider, not one per task.

### 3. Browser automation (`applications/ats/engine.py`, `page.py`)

- **Adapters:** solid for Greenhouse, Lever and Ashby (practice copies plus live). Workday
  and the general `Site` adapter are newer. There's nothing specific for iCIMS,
  SmartRecruiters or Oracle, which together are 11% of open roles.
- **`Site` adapter:** finds Apply by button-text regex, decides "is this a form" by
  counting inputs, and signs in by heuristics. There is:
  - no AI fallback when the regex misses (an Apply link with unusual text or an icon);
  - no reading of forms inside iframes (many company sites embed their ATS);
  - no retry with other locators and no state recovery;
  - a 20-second timeout that heavy single-page sites exceed.
- **Form reader (`page.py`)** reads the main document only: labelled inputs, selects,
  radios, checkboxes and comboboxes. It doesn't handle date pickers, typeahead lists with
  delayed options, repeatable sections or conditional questions that appear after an
  answer, beyond one pass per page.
- **Submission evidence:** confirmation is matched by text. There's no "submission
  unverified" state for a timed-out or ambiguous submit.

### 4. State and duplicates (`models/application.py`)

- Application `status` is a string with 11 values that mix preview and submission
  states. There's no explicit screening state per job, and no `submission_unverified`.
- Duplicates: one application per (user, job), and jobs are deduplicated by fingerprint.
  The same role listed by two sources with different URLs, or the same requisition on two
  boards, can become two applications. No requisition ID is stored.

### 5. Knowledge base and answers (`services/knowledge`, `services/clarifications`)

- Markdown knowledge plus keyword retrieval and an answer library exist. Answers must be
  verbatim-grounded quotes, which is safe but rigid. A short tailored "Why this company"
  answer can't be produced without an AI.

### 6. Dashboard

- The Automation page shows the current task and recent applications. It doesn't show
  screening counts, rejection reasons, scores, AI cost or confirmation evidence, and
  there's no single action-required inbox (clarifications, sign-in, CAPTCHA and failures
  live on different pages).

## What is solid and should be kept

- Postgres task queue with idempotent keys, leases, crash recovery and emergency pause.
- Encrypted credential vault, shared-password accounts, Gmail verification restricted
  to the employer's own domains, and secrets kept out of AI, logs and git.
- AI router with schema-validated outputs, untrusted-context fencing, provider fallback
  that never switches to paid without consent, and usage logging.
- Practice copies of Greenhouse, Lever, Ashby, Workday and generic sites for safe
  end-to-end tests. 440+ backend tests.

## Recommended order (see ROADMAP.md, M18–M27)

1. **Screening first (M19).** Fetch descriptions for shortlisted roles from public ATS
   JSON; extract mandatory requirements deterministically; reject PhD-only, graduate-only,
   wrong graduation date and wrong-country roles; then score relevance 0–100 with the
   75/55 thresholds. Cheap filters run before any AI call.
2. **State machine (M20).** Explicit application states, `submission_unverified`,
   requisition-level duplicate checks.
3. **Browser overhaul and adapters (M21–M22).** iframe forms, retries, date and typeahead
   fields; then iCIMS, SmartRecruiters and Oracle adapters.
4. **General browser agent (M23).** An AI step proposes one action at a time from an
   accessibility snapshot for unfamiliar sites. Deterministic actions are tried first.
5. **Autonomy (M24).** Scope-based pre-authorization (score, role types, locations,
   daily cap) replaces the fixed three-system list. Routine choice questions are
   answered from the profile, and resumed applications re-run automatically.
