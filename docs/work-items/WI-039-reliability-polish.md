# WI-039: A failed first sync says so and can be tried again; an approval stays where it was made; a server that cannot send says so on each destination

- **Status:** In progress
- **Milestone:** M6 (release readiness: interface polish)
- **Requirements:** FR-03, FR-04 (first sync of a followed channel), FR-01 (approving accounts), FR-15 (destinations)
- **Spec sections:** §4, §3, §9, §11, §17.4
- **Depends on:** WI-037 (merged) · ADR-0020 (follow rate limit)

## Outcome

When a channel's first sync fails, its row on Channels says "First sync failed" and offers "Try again", which starts it again at once; before, the row said "Waiting for first sync" until the next scheduled check, or for ever when automatic checks were off. On Admin, an approved or rejected account keeps its place in the list with the outcome written in it, so the outcome is seen where the tap was made and the next account's buttons do not move under the thumb. On a server with no notification key, each destination says that nothing can be sent, and offers no test that can only be refused.

Approved by the owner's plan of 2026-12-13 (the reliability slice, third of five pieces): UX-098 with "Say so, offer Try again" and no change to the scheduler; UX-101; UX-103.

## In scope

- **UX-098.** The subscription answer gains `first_sync_failed`: the subscription is on, its first sync has not finished, and the latest first sync's job failed. A new route, `POST /subscriptions/{id}/first-sync`, starts the first sync again when, and only when, that is true; otherwise it changes nothing. A restart counts against the hourly follow limit, as following and resuming do (ADR-0020), and is refused at the limit with when to try again. The row says "First sync failed" and has a "Try again" button.
- **UX-101.** A decided account stays in the waiting list, at the same height, with "Approved X: they can sign in now." or "Rejected X. …" in place of its buttons; the keyboard focus moves to that sentence.
- **UX-103.** When the server cannot add destinations (`can_add` false), a destination that is on says "On, but nothing can be sent until notifications are set up on this server." in place of "On: new summaries are sent here.", and no row has a "Send test message" button. Turning off and removing stay.

## Out of scope

- The scheduler's own retry of a failed first sync at each check (`scheduling/tick.py`) stays as it is; the owner chose no automatic change.
- Showing the failure's technical reason: `last_error` holds YouTube's and yt-dlp's wording, which is not written for the person and may name internals. The row says it failed and offers the retry; the Schedule page keeps the per-run detail.
- Refusing a resume at the hourly limit: resuming already counts towards the limit, but is not refused at it (WI-020's choice). Recorded under Follow-ups.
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
| C7 | After Approve or Reject the account's row stays, the same height, says the outcome where its buttons were, and has the focus; the next row's buttons do not move | component | Vitest; the browser test checks the next row's position |
| C8 | With `can_add` false each destination says nothing can be sent there and has no test button; with it true, rows are as before | component | Vitest |

Failure cases: wrong user (C4) · duplicate (C3) · rate limit (C5) · a refused retry shown to the person (C6).

## Interface

- Key tasks: T3 (follow a channel and see it working), T8 (approve a waiting account), T6 (set up a destination).
- States: first sync waiting · running · failed · finished · paused; retry pending · refused; account waiting · approved · rejected · failed; destination on, off, and on a server that cannot send.
- Findings addressed: UX-098, UX-101, UX-103.

## Approach

- **Where "failed" comes from.** The first sync's job, not the run: the job's last attempt failing is what ends a first sync (a run left pending by a killed worker has a failed job too), and the scheduling feature's progress reads it the same way. The condition is one SQL expression beside the subscription queries, loaded with each subscription the routes answer with (`with_expression`), so that the list and each change answer alike. A subscription is read afresh at the end of a change, so the answer includes the first sync the change started.
- **Why not reuse the scheduling feature's progress.** Scheduling sits above channels (import layers); channels cannot import it, and the one condition is short.
- **The restart** takes the subscription's row lock, as resuming does, re-checks the condition under it, checks the hourly limit, and calls `start_initial_sync`, which already refuses a second active job for the key. A no-op answers 200 with the subscription as it is: the person sees its present state.

## Steps

1. Work item, roadmap row.
2. Backend tests for C1 to C5 (failing), then the expression, the service function and the route; `make api-types`.
3. The Channels row (C6).
4. The waiting accounts (C7).
5. The destination rows (C8).
6. Screenshots, browser test, findings, `/done-check`.

## Progress

2026-12-13: started from the owner's plan; branch `wi-039-reliability-polish` from `main` at #28.

## Done checklist

- [ ] Every criterion has a passing test
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [ ] Nothing unlisted was added
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (change, security, reliability, UX); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
