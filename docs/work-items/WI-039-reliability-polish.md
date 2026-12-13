# WI-039: A failed first sync says so and can be tried again; an approval stays where it was made; a server that cannot send says so on each destination

- **Status:** In review
- **Milestone:** M6 (release readiness: interface polish)
- **Requirements:** FR-03, FR-04 (first sync of a followed channel), FR-01 (approving accounts), FR-15 (destinations)
- **Spec sections:** §4, §3, §9, §11, §17.4
- **Depends on:** WI-037 (merged) · ADR-0020 (follow rate limit)

## Outcome

When a channel's first sync fails, its row on Channels says "First sync failed" and offers "Try again", which starts it again at once; before, the row said "Waiting for first sync" until the next scheduled check, or for ever when automatic checks were off. On Admin, an approved or rejected account keeps its place in the list with the outcome written in it, so the outcome is seen where the tap was made and the next account's buttons do not move under the thumb. On a server with no notification key, each destination says that nothing can be sent, and offers no test that can only be refused.

Approved by the owner's plan of 2026-12-13 (the reliability slice, third of five pieces): UX-098 with "Say so, offer Try again" and no change to the scheduler; UX-101; UX-103.

## In scope

- **UX-098.** The subscription answer gains `first_sync_failed`: the subscription is on, its first sync has not finished, and the latest first sync ended without success (its job finished, and the job or the run failed). A new route, `POST /subscriptions/{id}/first-sync`, starts the first sync again when, and only when, that is true; otherwise it changes nothing. A restart counts against the hourly follow limit, as following and resuming do (ADR-0020), and is refused at the limit with when to try again. The row says "First sync failed" and has a "Try again" button.
- **The hourly limit refuses a resume too.** Spec §11 says a user "follows or resumes at most `NT2W_FOLLOWS_PER_HOUR` channels in an hour", and one more answers 429; the code counted a resume but never refused one, so pausing and resuming a channel whose first sync never finished asked YouTube without limit (found by the security review). One refusal message now serves following, resuming and retrying.
- **UX-101.** A decided account stays in the waiting list, at the same height, with "Approved X: they can sign in now." or "Rejected X. …" in place of its buttons; the keyboard focus moves to that sentence.
- **UX-103.** When the server cannot add destinations (`can_add` false), a destination that is on says "On, but nothing can be sent until notifications are set up on this server." in place of "On: new summaries are sent here.", and no row has a "Send test message" button. Turning off and removing stay.

## Out of scope

- The scheduler's own retry of a failed first sync at each check (`scheduling/tick.py`) stays as it is; the owner chose no automatic change.
- Showing the failure's technical reason: `last_error` holds YouTube's and yt-dlp's wording, which is not written for the person and may name internals. The row says it failed and offers the retry; the Schedule page keeps the per-run detail.
- UX-008 (Channels and Admin polish) waits for the owner's watch of real people using NT2W (plan of 2026-12-13).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The list says `first_sync_failed` true only for an enabled subscription whose first sync has not finished and whose latest first-sync job failed: not while one is waiting or running, not after it finished, not when paused, not after a newer one started | integration | Follows through the API, sets the job's status, reads `/subscriptions` for each case |
| C2 | `POST /subscriptions/{id}/first-sync` on a failed first sync queues a new first sync (a request, a run and a discovery job) and answers the subscription with `first_sync_failed` false | integration | Fails the job, posts, reads the rows and the answer |
| C3 | The route changes nothing for a first sync that is waiting, running or finished, or a paused subscription; posting twice queues one job | integration | Posts in each state; counts jobs and requests |
| C4 | Another user's subscription, a missing one and a malformed ID get the same 404; the route needs a signed-in user and refuses a request from another site | integration | Second user posts to the first user's ID; signed-out and cross-site posts |
| C5 | A restart past the hourly follow limit is answered 429 with Retry-After and writes nothing; a restart counts against the limit | integration | Limit of two: follow two, fail one, restart (refused); follow one, fail it, restart, then a follow is refused |
| C6 | The row says "First sync failed" with a "Try again" button; pressing it calls the route, refreshes the list and announces it; a refusal is shown in the row; a paused row offers no retry | component | Vitest with the fake API |
| C7 | After Approve or Reject the account's row stays, the same height, says the outcome where its buttons were, and has the focus, so the next row's buttons do not move | component | Vitest; the browser test checks the row's height before and after |
| C8 | With `can_add` false a destination that is on says nothing can be sent there, turning one on does not promise it, and no row has a test button; with it true, rows are as before | component | Vitest |
| C9 | Resuming a channel whose first sync never finished, past the hourly limit, is answered 429 with Retry-After, stays paused and starts nothing; resuming one whose first sync finished is not limited | integration | Limit of two: follow two, pause one, resume it |

Failure cases: wrong user (C4) · duplicate (C3) · rate limit (C5) · a refused retry shown to the person (C6).

## Interface

- Key tasks: T3 (follow a channel and see it working), T8 (approve a waiting account), T6 (set up a destination).
- States: first sync waiting · running · failed · finished · paused; retry pending · refused; account waiting · approved · rejected · failed; destination on, off, and on a server that cannot send.
- Findings addressed: UX-098, UX-101, UX-103.

## Approach

- **Where "failed" comes from.** The latest first sync's job has finished, and the job failed (which includes a run a killed worker left pending) or the run did (a worker stopped after marking the run failed gives its job back, and the next attempt, with nothing to do, succeeds: found by the reliability review). The Schedule page reads a run the same way (`scheduling/progress.py`). The condition is one SQL expression beside the subscription queries, loaded with each subscription the routes answer with (`with_expression`), so that the list and each change answer alike. A subscription is read afresh at the end of a change, so the answer includes the first sync the change started.
- **Why not reuse the scheduling feature's progress.** Scheduling sits above channels (import layers); channels cannot import it, and the one condition is short.
- **The restart** takes the user's row lock, as following does (and now resuming), reads the condition under it, checks the hourly limit, and calls `start_initial_sync`, which already refuses a second active job for the key. A no-op answers 200 with the subscription as it is: the person sees its present state.

## Steps

1. Work item, roadmap row.
2. Backend tests for C1 to C5 (failing), then the expression, the service function and the route; `make api-types`.
3. The Channels row (C6).
4. The waiting accounts (C7).
5. The destination rows (C8).
6. Screenshots, browser test, findings, `/done-check`.

## Progress

2026-12-13: started from the owner's plan; branch `wi-039-reliability-polish` from `main` at #28. Built C1 to C9; reviews answered.

## Done checklist

- [x] Every criterion has a passing test
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [x] Nothing unlisted was added
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (change, security, reliability, UX); findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-13, on this branch.

- **Checks.** `make check`, run after the last code change: exit 0; 1,729 backend tests passed, 274 frontend tests passed. `make browser-test`, run after the last change: 199 passed, 27 skipped, none failed. `make screenshots`: 69 passed, run after the last change.
- **Criteria.**
  - C1: `backend/tests/integration/channels/test_first_sync_retry.py`, the `test_c1_*` tests (job failed; run failed and job then succeeded; run failed while the job still runs; waiting, running or retrying; finished; paused; resumed; a failed check of past dates).
  - C2: `test_c2_trying_a_failed_first_sync_again_queues_a_new_one_and_answers_it_is_no_longer_failed`.
  - C3: the `test_c3_*` tests (waiting, running or retrying; finished; paused; twice).
  - C4: `test_c4_another_users_subscription_answers_like_a_missing_one_and_starts_nothing`; the route added to the signed-out, suspended and other-site tests in `test_subscriptions.py`; classified in `tests/integration/test_every_route.py`, whose sweep checks the second user, 401, 403 and other-site refusal.
  - C5: `test_follow_rate.py::test_wi039_c5_*`.
  - C6: `frontend/src/features/channels/channels-page.test.tsx`, "a first sync that failed (WI-039 C6, UX-098)".
  - C7: `frontend/src/features/admin/waiting-accounts.test.tsx`; `frontend/e2e/admin.spec.ts`, the approval test, which checks the row keeps its height and the outcome has the focus.
  - C8: `frontend/src/features/notifications/notifications-page.test.tsx`, the two "WI-039 C8" tests.
  - C9: `test_follow_rate.py::test_wi039_c9_*`.
- **Tests first.** The backend tests of C1 to C5 failed before the code (`KeyError: 'first_sync_failed'`); C6, the run-failed C1 test and C9 failed before their changes.
- **Mutations**, each run on committed code and each failing at least one test: no `enabled` condition; no "not finished" condition; any unsucceeded job counted; the oldest run read; any trigger counted; no rate check on restart; restart always; no read-back after a pause; no `populate_existing`; no resume limit; the job alone, not the run; an unfinished job counted; on the frontend, no failed status, no focus after a restart, the test button always shown, the turn-on promise on a keyless server, decided rows dropped, no focus on a decision, rows unsorted.
- **Screenshots** (`frontend/screenshots/`, not committed): `channels-{phone,desktop}-{light,dark}-list.png` (the failed row), `admin-{phone,desktop}-{light,dark}-approved.png` (the decision in its row), `notifications-{phone,desktop}-{light,dark}-not-set-up.png`. Before, kept for this review: the same scenes from the run of WI-038, showing "Waiting for first sync", the status above the list, and "On: new summaries are sent here." with "Send test message".
- **Reviews.**
  - Security: no findings. It noted the pre-existing unlimited pause and resume, fixed here as C9 because §11 already required it, and that the work item named the wrong lock (corrected).
  - Reliability: one finding, fixed. A run marked failed whose job then succeeded (a worker stopped between the two) was not counted as failed; the condition now counts it, with a test. Also noted, recorded under Follow-ups: the scheduler's own restarts count against the hourly limit.
  - Change: fixes applied. One refusal message for following, resuming and retrying ("You have reached the limit of N channels followed, resumed or retried in an hour."), asserted on a follow after a retry; the specification records the route and the counting (its own commit); the `populate_existing` comment names the real trap; the announcement after Try again reads the answer; names and test grouping tidied; the work item's lock, C7 and Approach brought into line with the code. Kept: `query_expression` with `with_expression`, which the reviewer judged sound.
  - UX: UX-098, UX-101 and UX-103 resolved. Fixed: turning a destination on, on a server that cannot send, no longer promises summaries; the failed row's wording. Recorded: no reason given for a failed first sync (UX-104), old failure advice on a keyless server (UX-105), the waiting count after a decision.
- **Not verified.** The restart against the real worker and YouTube: the tests set job and run states in SQL. Two restarts, or a restart and a follow, at the same moment: argued from the user-row lock and the unique index of active jobs, not tested. A screen reader reading the focused outcome on Admin: not tried by hand.

## Follow-ups

- **Why a first sync failed is not shown anywhere a person can read it.** The Channels row and the Schedule page both say only that it failed; `last_error` holds YouTube's and yt-dlp's wording. A short reason in the person's words (channel gone, YouTube unreachable) would tell them whether trying again can help. A row in `docs/ux/findings.md` (UX-104).
- **The scheduler's own restarts count against the hourly limit.** `scheduling/tick.py` restarts a failed first sync at each check through `start_initial_sync`, which writes a first-sync request in the user's name; a person with several failing channels can find following refused after a check. Pre-existing (WI-019, WI-029); the refusal no longer says "you have followed", only that the limit is reached.
- **The waiting count does not include decided rows.** After an approval the heading says "(4)" above five rows, one decided, until the page is next loaded. Left: the decided row says what happened.
- **Old failure advice on a server that cannot send.** A destination's last failure may end with the platform's "remove it and add it again", which cannot be done while the key is missing (UX-105).
