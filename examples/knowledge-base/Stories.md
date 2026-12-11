# Stories

## A technical challenge
- Situation: At Example Corp the nightly report export kept timing out.
- Task: Make the report reliable before the quarterly review.
- Action: Profiled the job, found row-by-row inserts, switched to batched incremental
  queries and added an index.
- Result: Runtime dropped from 12 minutes to under 1 minute, with no failures since.

## Working on a team
In a four-person class project I set up the shared API contract early, which let the
frontend and backend halves work in parallel without blocking each other.

## A time I made a mistake
I once merged a migration without testing the downgrade. It failed in staging. Since
then I test upgrade and downgrade in CI.
