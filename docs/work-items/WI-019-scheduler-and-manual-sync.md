# WI-019: Channels are checked at the times each user chooses, catch up after downtime, and can be checked for any past date on request

- **Status:** Done
- **Milestone:** M2 (slices 5 and 6)
- **Requirements:** FR-05, FR-06, FR-02 (private schedules, shared discovery), FR-01 (authorisation of manual sync), FR-08
- **Spec sections:** §4, §10 (`schedules`, `sync_history`), §11 (Schedule page; schedule and sync routes), §13, §16, §17.3, §17.4
- **Depends on:** WI-008 (queue), WI-009 (channels), WI-015 (discovery, initial sync, `sync_history`, the watermark) · decisions OD-06 (decided here under delegation, ADR-0015), OD-24 (Open; only the limits this slice needs are set, as settings)

## Outcome

On the Schedule page a user sees when their channels are checked (08:00, 12:00 and 20:00 in their time zone until they change it), changes the times or picks an interval, or pauses automatic checks. They can ask for today, yesterday, a past date or a range of dates, for one channel or all, and leave: the request returns at once and its progress (waiting, checking, done, failed) shows under Recent checks. A scheduler process checks each due schedule once, even with two running, and after downtime catches up from each subscription's last successful check without doing any video's work twice.

## In scope

- A `schedules` table: one row per user (check times of day, or an interval in minutes; enabled; next check), private. Until a user saves their own, the operator's default times apply; the scheduler writes that default down the first time it is needed.
- A parent `sync_requests` table (§10: "parent run/grouping may be added"): one row per initial sync, scheduled check of a user's channels, or manual request; `sync_history` rows (one per subscription) belong to one. `trigger_type` moves to the parent.
- The scheduler: `python -m nt2w.scheduler_main`, a compose service, a tick every `NT2W_SCHEDULER_TICK_SECONDS`. Each tick, in one transaction under a PostgreSQL advisory lock: claim due schedules, advance them past now (missed checks coalesce into one), and for each due user's enabled, first-synced subscriptions that have no scheduled or initial run in progress, write a run whose window starts at the earlier of the watermark and the three-date lookback, bounded by `NT2W_SYNC_MAX_DAYS` (a shortened window is recorded and shown).
- Coalescing: in one tick, one discovery job per channel and window, shared by every user's run with that window (all checks on time have the same three-date lookback); a catch-up after an outage has its own job. The job asks YouTube once and completes each run with its own count and watermark.
- The watermark moves only on a successful initial or scheduled run (to its window's end, never back); a manual run never moves it and never marks the first sync.
- Manual sync: `POST /sync-requests` with `from_date`, `to_date` and an optional `subscription_id`; 202 with the request's ID and status. Local dates become UTC windows (historical dates end at the next local midnight, today at the request's moment); future dates, reversed or over-long ranges and paused subscriptions are refused. Asking again for the same dates and channels while the first is unfinished returns the first. At most `NT2W_MANUAL_SYNCS_PER_HOUR` per user.
- Progress: `GET /sync-requests` (newest first, cursor) and `GET /sync-requests/{id}` with each channel's run. A run whose job failed without the run being marked shows as failed (WI-015 follow-up).
- `GET /schedule`, `PUT /schedule`.
- The **Schedule page** (brief T7): automatic checks, check now, recent checks, every state, phone and desktop.
- ADR-0015 (OD-06); spec §2, §10, §11, §17.1, §17.4 brought in line (`/spec-change`).

## Out of scope

- A per-user time zone: M4 slice 2. Everyone has `NT2W_DEFAULT_TIMEZONE`, which the page names.
- Notifications for scheduled and manual runs (the `notify` flag of §11's example): M5 slices 2 and 3.
- Rate limits and quotas beyond the two this slice needs (OD-24, M6 slice 6).
- An administrator's view of all runs and jobs: M6 slice 2.
- Coalescing across ticks, or of manual runs with scheduled ones: each tick's channel windows are merged; others run separately (discovery of one video is still saved once, AC-06).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-04 | A manual sync of a historical local date discovers only that date's eligible uploads, and asks yt-dlp when the feed does not reach back | integration | `test_sync_requests.py`: a past date becomes its local day in UTC; a feed that stops short; only the uploads of that date are saved; `test_windows.py` for the boundaries |
| AC-05 | After missed scheduled checks, one catch-up run per subscription discovers the missed uploads from the watermark, and no video already queued or processed is queued again | integration | `test_scheduler.py`: schedule overdue by days, watermark five days back; one tick; window from the watermark; a known processed video is not re-queued; a second tick adds nothing while the run is pending |
| C1 | One tick at a time: two schedulers ticking at once write one set of runs and advance each schedule once | integration (written first) | Two sessions tick concurrently; one holds the advisory lock, the other writes nothing |
| C2 | Next check: the next listed local time after now, in the user's zone; a time skipped by a clock change is read with the offset before the change (London's 01:30 runs at 02:30 BST), a repeated one once; an interval counts from now; missed checks coalesce into one | unit | `test_check_times.py` with Europe/London and Asia/Singapore |
| C3 | Who is checked: enabled subscriptions of an active user with no initial or scheduled run in progress; one whose first sync failed has its first sync started again; a disabled schedule is not due; a window longer than the limit, or a catch-up too long for YouTube to list, is shortened and marked | integration (written first) | `test_scheduler.py` |
| C4 | Coalescing: users due in one tick on one channel with the same window share one discovery job; YouTube is asked once; each run gets its own count and watermark; a paused one is cancelled while the other succeeds; a catch-up has its own job, and its failure fails no one else | integration | `test_scheduler.py` |
| C5 | The watermark moves only when an initial or scheduled run succeeds, to its window's end, never backwards; a failed or manual run leaves it, and a manual run does not mark the first sync | integration | `test_scheduler.py`, `test_sync_requests.py` |
| C6 | Manual windows and refusals: today ends at the request, a past date at the next local midnight; a future date, a range ending before it starts or longer than `NT2W_SYNC_MAX_DAYS`, a paused subscription and no enabled subscriptions are refused with a reason and write nothing | unit + integration (written first) | `test_windows.py`; `test_sync_requests.py` |
| C7 | Duplicates and limits: the same dates and channels while unfinished return the first request, even sent twice at once; more than the hourly limit answers 429 with `Retry-After` | integration (written first) | `test_sync_requests.py` |
| C8 | Wrong user: another user's request or subscription ID answers exactly as a missing one; lists hold only the user's own; one user's schedule is never seen or changed by another; signed out 401; cross-site 403 | integration (written first) | `test_sync_requests.py`, `test_schedule_routes.py` |
| C9 | Progress: a request is pending, running, succeeded, failed or cancelled from its runs; a pending run whose job failed counts as failed; counts of channels and videos | integration | `test_sync_requests.py` |
| C10 | Schedule: a user who never saved one gets the default; times are 1 to 24 distinct times of day, or one interval of at least the minimum; next check shown; a paused schedule has none | integration | `test_schedule_routes.py` |
| C11 | The scheduler process ticks until stopped, survives a failing tick, and marks itself alive; settings bounded | unit + integration | `test_scheduler_main.py`, `test_sync_settings.py` |
| C12 | The page: loading, empty, error, default and saved schedule, refused save and request, every run status, long and Chinese names, the request shown at once with its progress | component | `schedule-page.test.tsx` |
| C13 | In a browser at phone and desktop widths: change the check times and save, request a check, see it under Recent checks; axe in light and dark; no sideways scroll at 320 px | end-to-end | `schedule.spec.ts`, `shell.spec.ts` |

Failure cases: two schedulers (C1), catch-up after downtime (AC-05), duplicate requests (C7), out-of-range and future dates (C6), wrong user (C8), crash between tick and job (the tick's writes are one transaction: runs, jobs and the advanced schedule commit together or not at all).

## Interface

- Key task T7, "Check a specific day": ask for a past date or range for one channel or all; see the run's progress and result without waiting on the page. Principle 5 (never wait on a job), principle 6 (pause before remove: automatic checks can be paused, keeping the times), principle 7 (the page says schedules are private).
- States: loading · empty (no checks yet; no channels to check) · checking · error · success · failed run · shortened window · long and Chinese channel names.
- Open findings for this page: none.

## Approach

ADR-0015 records the scheduler: no APScheduler; a small process with an asyncio loop whose tick takes a transaction-scoped advisory lock, so a second scheduler skips the tick. PostgreSQL holds the schedules, their next check and the watermarks; the tick only triggers. The tick writes requests, runs, jobs and outbox events, and the schedule's next check, in one transaction: a crash before commit writes nothing and the next tick does it; after commit the jobs exist and the schedule has moved.

Shared discovery: one job per channel and window per tick. `sync_history.job_id` stops being unique, and the discovery job completes every pending run that shares it. Request status is derived when read, from its runs and their jobs, so it cannot drift.

## Steps

1. Work item, ADR-0015, open decisions, spec.
2. Schema: `schedules`, `sync_requests`; `trigger_type` on the request; `sync_history.request_id`, `window_shortened`, `job_id` not unique. Initial sync writes its request. Discovery completes all runs of its job.
3. Window and next-check functions (pure), with tests.
4. Failure tests for the tick; the tick; the scheduler process and compose.
5. Failure tests for manual sync; the service and routes; progress; schedule routes.
6. The Schedule page; API types; component, browser tests; screenshots.
7. Done-check.

## Progress

2026-12-08: built as planned. Failure tests first for the tick (two schedulers, a crash before commit), catch-up, duplicates, refusals and the wrong user; then the tick, the scheduler process, manual sync, the schedule routes and the Schedule page. Done-check: four reviews (below); their findings changed the coalescing, the catch-up, first-sync retries, the default schedule, the re-queueing of failed videos and much of the page's wording. `m1-integration` (with WI-018) merged in at 0982615; every check below was run after that merge and the last code change.

### Decisions taken (under the owner's delegation; owner to confirm)

- **OD-06 (ADR-0015): no APScheduler.** A small process ticks every 60 s; each tick is one transaction under `pg_try_advisory_xact_lock`, so a second scheduler idles. Spec §2, §10, §11, §16, §17.1, §17.4 and §18 say so.
- **One schedule per user**, `GET`/`PUT /schedule`, not §11's illustrative `/schedules` collection: several daily times or one interval, which FR-05's "times or intervals" allows. A user who never saved one has the operator's default; the scheduler writes it down marked `is_default`, and it follows the operator's default times.
- **`/sync-requests`, not §11's illustrative `/sync-runs`**: a request (initial sync, scheduled check of a user, or manual) groups one run per channel, in a new `sync_requests` table; `trigger_type` moved there. Status is derived when read, so a pending run whose job failed shows as failed (the WI-015 follow-up).
- **Coalescing only for the same window**: in one tick, users' runs on one channel with the same window share a job (every check on time has the same three-date lookback); a catch-up has its own, so that one user's long walk cannot fail another's check (security and reliability reviews).
- **A catch-up too long for YouTube to list** (more uploads than the history walk lists) is checked from the usual lookback instead, marked shortened, and the page says so and suggests a check of the earlier dates. The watermark then moves past the gap, as a window cut to `NT2W_SYNC_MAX_DAYS` does.
- **A failed first sync is started again at the user's next scheduled check**, with the same key as following anew; before, only pausing and resuming retried it.
- **Manual runs never move the watermark** nor mark the first sync: they cover dates the user chose.
- **A video's processing is queued again after it failed, at most three failed jobs per video** (`MAX_FAILED_PROCESSING_JOBS`): scheduled checks find the same videos again and again (FR-08, bounded retries). WI-015 re-queued without a bound.
- **A saved schedule's next check is at least the minimum interval after the last scheduled check**, so that saving again and again cannot check more often than the operator allows.
- **Manual dates before 2005 are refused** (YouTube has no older videos); `0001-01-01` was a 500.
- **Limits are settings** (OD-24 stays open): `NT2W_SCHEDULE_DEFAULT_TIMES`, `NT2W_SCHEDULE_MIN_INTERVAL_MINUTES` (5), `NT2W_SCHEDULER_TICK_SECONDS` (60), `NT2W_SYNC_MAX_DAYS` (31), `NT2W_MANUAL_SYNCS_PER_HOUR` (10).
- **Run errors are not shown to users** (they can hold paths); the page says a channel could not be checked and what tries again, and claims no cause.
- Everyone has `NT2W_DEFAULT_TIMEZONE` until M4 slice 2; the page names it as NT2W's time zone.
- `compose.yaml` now passes `NT2W_DEFAULT_TIMEZONE` to the backend services; it did not before.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see what is not theirs
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, light and dark
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All run in this session after the last code change and after merging `m1-integration` (0982615).

- `make check`: exit 0. "195 files already formatted", "All matched files use Prettier code style!", "All checks passed!", "Contracts: 1 kept, 0 broken.", "Success: no issues found in 195 source files", "1119 passed in 86.98s (0:01:26)", Vitest "Test Files 17 passed (17)", "Tests 165 passed (165)".
- `make browser-test`: first run "1 failed", "122 passed (17.1s)": `accessibility.spec.ts` "the open account menu passes axe in light" (phone), `AbortError` from `animation.finished` in `finishAnimations`, a test this item does not touch. Second run, nothing changed: exit 0, "123 passed (17.0s)", "4 skipped" (width-specific tests).
- `make screenshots`: exit 0, "49 passed (13.2s)". Looked at: Schedule top, empty, checks, checks with a channel list open, end of the list, a refused time and refused dates, phone and desktop, light and dark.
- `make stack-test`: exit 0, "stack-test passed" (the new `scheduler` service among the non-root, health-checked services).
- Mutation checks (changed by hand, tests run, change undone): the coalescing key without the window, `test_c4_a_catch_up_has_a_job_of_its_own_and_its_failure_fails_no_one_else` failed; the focus move after removing a time, the component test "keeps the focus where a removed time was" failed.
- AC-04, AC-05 and the scheduler gate: recorded in `docs/traceability.md`.
- Reviews:
  - reliability-reviewer: two blockers, two should-fix, four notes. Fixed: one run's `TooManyUploads` failed every coalesced run, for good (coalescing by window, and the catch-up fallback); failed videos re-queued by every check (bounded at three failed jobs); a failed first sync never checked again (restarted by the tick); a shared job saving a paused run's window (moot: shared runs now have one window); a paused run failed rather than cancelled on the last attempt; manual de-duplication matching a removed channel's request (channels compared run by run); tick duration not logged (logged, with a warning past the interval). Left: a SIGTERM while the last attempt records failure can leave a job succeeded with its runs failed (narrow; the next check recovers); 500 schedules a tick at one moment slip a tick per 500.
  - security-reviewer: no access-control finding. Fixed: a long catch-up failing other users' checks (as above); saving the schedule repeatedly to check every tick; a year-1 date answering 500. Tests added: run error text not in the API, cross-site `PUT /schedule`, early dates.
  - change-reviewer: ready after small fixes. Fixed: a scheduler-written default stopped being shown as the default; a failed first sync said the next check tries again when none would (now true); tick duration; the meaning of `NT2W_SYNC_MAX_DAYS`; ADR and work-item DST wording; §17.4's cron sentence; three readability spots; the weak paused-schedule and scheduler-process tests (C3, C11).
  - ux-reviewer: eight findings, recorded as UX-050 to UX-057 in `docs/ux/findings.md`; UX-050 (severity 3, a one-channel check never named its channel) and five more fixed; UX-054 (forms offered with no channels), UX-055 (a time zone of one's own) and UX-057 (small details) partly fixed and left open.

Not verified: real YouTube or yt-dlp (all sources faked; how often a 31-day catch-up exceeds the history walk's limit is reasoned, not measured); the tick's duration at scale; native date and time pickers on iOS and Android; a real screen reader (axe and accessible names only); two scheduler containers at once (two sessions in one process are tested).

## Follow-ups

- A user's own time zone (M4 slice 2): schedules, windows and the page use `NT2W_DEFAULT_TIMEZONE` until then.
- Notifications for scheduled and manual runs, and §11's `notify` flag (M5 slices 2 and 3).
- Explicit reprocessing of a video that failed three times, and an administrator's view of runs and jobs (M6 slice 2).
- OD-24: per-user quotas and fair admission; a manual "all channels" range fans out to every subscription, bounded only by the hourly limit and the range.
- Coalescing across ticks, and of manual runs with scheduled ones.
- `accessibility.spec.ts`'s `finishAnimations` rejects when an animation is cancelled (one flaky run here).
- The browser-test stack runs the worker and now the scheduler. Made-up channels followed in browser tests may make the worker ask YouTube (unchanged since WI-009); if a default check time (08:00, 12:00, 20:00 in the stack's zone) falls during a run, the scheduler also restarts their failed first syncs. The browser tests answer every manual check themselves.
- UX-054, UX-055 and UX-057 for the next change to this page.
- Owner to confirm: ADR-0015 and the decisions above.
