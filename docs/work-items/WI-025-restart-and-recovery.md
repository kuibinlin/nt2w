# WI-025: The stack is stopped and started again, and nothing is lost

- **Status:** Done
- **Milestone:** M6 (slice 1)
- **Requirements:** FR-07 ("recover interrupted jobs after restart"), FR-08; spec §12 (reliability)
- **Spec sections:** §5, §12, §13 (AC-21), §17.3, §17.8
- **Depends on:** WI-001 (the stack test), WI-006 (sessions), WI-008 (outbox, leases, reclaim), WI-018 (library), WI-021 (settings) · no open decision

## Outcome

An operator stops and starts NT2W, or restarts PostgreSQL or Redis alone while the rest runs, and finds everything as it was: users stay signed in, and their subscriptions, settings, transcripts and summaries are still there. Jobs that were waiting, or running when the stack stopped, finish without anyone touching them.

## Why this is mostly proof

The recovery parts are built and tested one at a time:
- sessions live in PostgreSQL (WI-006), and data is kept on named volumes;
- Redis keeps an append-only file (AOF), and the outbox republishes any message Redis lost (WI-008);
- the dispatcher reclaims a job whose lease expired (WI-008);
- a worker stopped with SIGTERM gives its job back (AC-31);
- the scheduler catches up on checks missed while it was down (AC-05);
- the sweep removes job folders left by a killed worker (WI-011);
- each service survives a dependency that went away, through `pool_pre_ping` and its own retry loop.

No test yet restarts the real containers and checks the whole. This item adds that test. If the test exposes a fault, the fix belongs here.

## In scope

- A restart phase in `scripts/stack-test.sh`, run by `make stack-test` and CI on the stack the test already starts:
  1. **Before the restart:** an account (`create_admin`), signed in through the frontend so the test holds a session cookie; a subscription, videos, a transcript and a summary from a seed; a timezone saved through `PUT /api/preferences`; two no-op jobs in the states a stop leaves behind:
     - one **queued**: its message is published and waits in the Redis stream while the worker is stopped;
     - one **running, whose worker is gone**: its lease runs out, as a killed worker or a power cut leaves it.
  2. **Whole stack:** `make down`, then `make up` (the volumes are kept). Everything from step 1 is checked through the API with the same cookie, and both jobs reach `succeeded` within a deadline.
  3. **One dependency at a time:** `docker compose restart postgres`, then `redis`, while the rest runs. After each, the API answers with the same session, and a job queued after the restart is done.
- The seed for step 1, made-up content like `frontend/e2e/library-seed.sql`, or that file reused if it fits without bending it.
- Any fault the test finds, fixed with a test at the lowest level that shows it.

## Out of scope

- **Killing a worker in the middle of a job.** Already proven against real processes: the queue gate kills a worker with SIGKILL before and after its commit (WI-008), and AC-31 sends a real SIGTERM (WI-014). The stack test checks the state a kill leaves behind instead, because the stack has no job slow enough to interrupt without YouTube or a model.
- The transcription worker and the summary model, natively or in their containers. Downloads and models are not used in CI. `make up` and `make down` already start and stop the native ones (WI-023, WI-024).
- Backup and restore, and rebuilding after a lost volume: M6 slice 3.
- The Admin jobs page, metrics and alerts: M6 slice 2. No error-tracking service such as Sentry is planned (owner, 2026-12-09).
- Scheduler catch-up after downtime: AC-05, already proven (WI-019).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-21 | After the containers are restarted, accounts, subscriptions, jobs, transcripts and summaries are all still there | End to end (`make stack-test`) | Seeds them, runs `make down` and `make up`, and reads each back through the API with the session from before |
| C1 | A user signed in before the restart is still signed in after it, and their settings are unchanged | End to end | The same cookie reaches `/api/me` and `/api/preferences` after `make down` and `make up`; the timezone is still the one saved |
| C2 | A job queued when the stack stopped is done after it starts again, using one attempt | End to end | With the worker stopped, a no-op job is queued and its message published. After `make down` and `make up` the job is `succeeded` with `attempts = 1` |
| C3 | A job running when the stack stopped is reclaimed once its lease runs out and is then done | End to end | A no-op job is left `running` by a worker that no longer exists, its lease already expired. After the restart it is `succeeded`, and the lost attempt is counted |
| C4 | PostgreSQL restarted alone: the services recover without help, and no one is signed out | End to end | `docker compose restart postgres`; within a deadline the API answers through the frontend with the same cookie, and a new no-op job is done |
| C5 | Redis restarted alone: queued work still flows | End to end | `docker compose restart redis`; a no-op job queued afterwards reaches `succeeded` |

Failure cases tested: the interruption itself (C2, C3), the database going away (C4), the broker going away (C5). A wrong user and hostile input do not apply: this item adds no route.

## Approach

- **Extend the existing stack test; do not write a new one.** It already clones, installs and starts a throwaway stack under its own project name. A second script would start a second stack and copy that setup.
- Jobs are seeded with SQL through `docker compose exec postgres psql`, as the browser test seeds the library. A no-op job needs only its `processing_jobs` row and its `outbox_events` row.
- Each wait is a loop with a deadline that names what it waited for when the deadline passes. There are no fixed sleeps.
- The "running, worker gone" job is given a lease that has already expired, so the test does not wait the 120 seconds a real lease would take.
- It costs about one more `make up` in CI, roughly a minute. If it costs much more, split the restart phase into its own `make` target and CI step.

## Steps

1. Branch `wi-025-restart-and-recovery` from `first-version`; Status → In progress.
2. Seed and checks before the restart (AC-21 data, C1); run `make stack-test`.
3. Job states and the whole-stack restart (C2, C3); run it.
4. The single-dependency restarts (C4, C5); run it.
5. Fix whatever it found, each fix with its own test.
6. Traceability row for AC-21; roadmap row; `/done-check` with the change reviewer and the reliability reviewer.

## Progress

2026-12-09: drafted.

2026-12-09: built on the branch this session was given (not `wi-025-restart-and-recovery` from `first-version`, as step 1 says). Steps 2 to 4 done; the test exposed no fault, so step 5 had nothing to fix. The roadmap row is left to the owner. Choices made along the way:
- **Seed.** A small seed of its own, `scripts/stack-test-seed.sql`, not `frontend/e2e/library-seed.sql`: that one names the `browser-test` account and carries content for page tests. Reusing it would have meant naming the stack-test account `browser-test`.
- **No YouTube.** The full stack runs here, scheduler and worker included. A seeded subscription would get the operator's default schedule on the scheduler's next tick, and a check at 08:00, 12:00 or 20:00 would send discovery to YouTube for a made-up channel. So the account saves a paused schedule through `PUT /api/schedule` before the seed is loaded. The schedule is also read back as a setting.
- **Same cookie.** curl writes the cookie jar only at sign-in. Every later call sends that cookie and never saves a new one, so "still signed in" means the same session token.
- **Read back exactly.** The account, preferences, schedule, subscription, video with summary, and transcript timings are compared with one fixed expected text, before and after each restart. That proves the seed is right as well as kept. The waiting `process_video` job is read from the database. The API says "queued" even for a video whose job is lost, since discovery would queue it again.
- **C2.** The worker is stopped, the job queued, and the test waits until its message is in the `nt2w:jobs:noop` stream. The outbox would send a lost message again only after 900 seconds, so finishing within 60 seconds shows that Redis kept it.
- **C3.** The dispatcher is stopped before the `running` row is written, so the reclaim can only happen after the restart. The retry delay is the default (30 to 60 seconds), not shortened, so the test waits up to 120 seconds.
- **C4.** After `docker compose restart postgres` the test waits for `pg_isready`, then reads everything back once, without retrying. A stale pooled connection in the API would fail that read. It also waits for the scheduler to connect to PostgreSQL again: its connection shows in `pg_stat_activity`. Nothing else exercises the scheduler.
- **C5, stronger than planned.** Redis is stopped, a job is queued, and the test waits until the dispatcher logs that it could not publish and the outbox event is still unpublished. Then Redis is started, and the job must succeed. A `restart` would have been too short to make anything fail (reliability review).
- **No service restarted.** Each long-running service's `StartedAt` is the same before C4 and after C5, so none recovered by being restarted by Docker.
- `make criteria` now also reads `scripts/stack-test.sh`, which names AC-21.
- The stack test takes about 1 minute 35 seconds with cached images, about a minute more than before. It is not split into its own target.

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] No secret, credential or transcript text in logs, fixtures or commits (the stack-test password is random per run, sent on standard input, and never printed; the seed is invented text)
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled (change reviewer and reliability reviewer; two faults outside the test are under Follow-ups)
- [x] What was not verified is stated

## Evidence

All of these ran in this session, on 2026-12-09.

- `make stack-test` passed on cb60779 (the last change to the scripts), printing every WI-001 and WI-025 line and then `stack-test passed`. Earlier runs on each step's commit (83c0df2, e6d0dab, 69cecdc, 3d7d8ae, 69316e6) also passed.
- `make check` passed after the last change to code, scripts and traceability, with only this work item's text edited since: Ruff ("All checks passed!"), import boundaries, mypy ("no issues found in 241 source files"), 1429 backend tests passed, 221 frontend tests passed, and the API types up to date.
- `make criteria`: AC-21 is no longer listed; AC-09 and AC-33 remain.
- Reviews: the change reviewer said "ready after small fixes". Its findings were handled in 69316e6:
  - the waiting job is read from the database, not the API;
  - the scheduler must reconnect;
  - `StartedAt` replaces the restart count;
  - comments fixed, and the WI-001 labels prefixed.

  The reliability reviewer's findings on the test were handled in 69316e6 and cb60779: read back once after `pg_isready`, a real Redis outage, and the seeded job's outbox row. Its findings in the code are under Follow-ups.

**Not verified:**
- A Redis crash that loses the last second of AOF. Every stop here is graceful, and outbox replay after a loss is covered only by `backend/tests/integration/jobs/test_queue_gate.py`.
- A job in flight while the stack stops under Compose (out of scope; AC-31 covers SIGTERM).
- A lease that is still live at the restart and expires afterwards.
- The transcription worker and the summary model (out of scope).
- CI. The test ran on this Mac with Docker Desktop, not in GitHub Actions.

## Follow-ups

- **A result finished while PostgreSQL restarts is lost, and the work is done again** (reliability review; found by reading, not by the test).
  - Where: `backend/src/nt2w/jobs/worker.py`, `_complete_retrying_passing_errors`. It tries the save `SAVE_ATTEMPTS = 3` times, 0.5 seconds apart, so it gives up after about a second.
  - What happens: a PostgreSQL restart takes a few seconds. The save and then `_fail` both fail, and the job stays `running`. After its lease expires it is reclaimed, and the download and transcription, or the summary, run again.
  - Proposed fix: keep retrying with backoff while the lease has time left. The heartbeat stopped at most `NT2W_JOB_HEARTBEAT_SECONDS` before, and fencing rejects a save that comes too late.
  - Test: an integration test that refuses connections for about 5 seconds during the save.
  - Not fixed here because it changes lease and save behaviour, a risky area in which CLAUDE.md asks for the owner to see the approach first. It needs its own fix item.
  - **Fixed in 7b73a7f**, after the owner saw the approach. The save is tried again, after waits doubling from about 1 to 8 seconds with jitter, until one lease term (`NT2W_JOB_LEASE_SECONDS`) has passed since the work ended; then it gives up with an error in the log. The heartbeat now runs until the outcome is saved, not only while the work runs, so the lease holds whenever PostgreSQL answers. Each try checks the fencing token, so a late save raises `LeaseLost` and writes nothing. No new setting. Tests in `backend/tests/integration/jobs/test_database_outage.py`: the worker reaches PostgreSQL through a relay the test cuts for 5 seconds as the work ends, and the job ends `succeeded` with the work run once; a save tried again after another worker took the job writes nothing; the lease is extended while a save is retried. `test_worker.py` adds a save that keeps failing, given up after one (shortened) lease term.
- **A claim that fails while PostgreSQL is away leaves its job waiting 15 minutes** (reliability review).
  - Where: `worker.py`, `run_job`. When `claim_job` raises, Taskiq still acknowledges the message.
  - What happens: the job waits for `rearm_unanswered_events`, which re-arms it after `NT2W_JOB_REDELIVERY_SECONDS` (900). A backlog read during a short database restart stalls the same way. Nothing is lost.
  - Proposed fix: retry a transient `OperationalError` around the claim for a few seconds before giving up. It fits with the fix above.
  - **Fixed in c05173b.** A claim that raises `OperationalError` is tried up to four times in all, 3.5 to 7 seconds; a claim the database refuses (running elsewhere, finished, not yet due) is not tried again. Tests in `test_database_outage.py`: a claim made while the relay is cut succeeds once it is restored, and one made while it stays cut gives up after four tries, leaving the job queued. A longer outage still leaves the job to the outbox replay.
- `worker.py` says "Docker kills the process 10 seconds after SIGTERM". `compose.yaml` gives the job services `stop_grace_period: 30s`. The comment needs correcting; nothing is wrong in behaviour, since the 5-second wait is under both. **Fixed in 62742b6.**
- **Left open after those fixes** (reliability review of 7b73a7f to 62742b6; all low, none fixed):
  - An outage longer than one lease term (120 s by default) still throws away a finished result, and the work runs again. Saving later would still be safe, since fencing checks the token and status, not the expiry; the bound keeps a worker's slot from being held through a long outage. Changing it is a decision for ADR-0005.
  - SIGTERM while a save is being tried again: the worker waits only `SHUTDOWN_WAIT_SECONDS` (5), then the save is cancelled, the job is reclaimed after its lease and the attempt is used up. The shutdown wait could cover jobs whose work is done and whose save is pending, within Compose's 30 seconds.
  - When a save committed but its reply was lost, the next try raises `LeaseLost` and the log says the outcome was discarded, though it was saved. Only the log is wrong.
  - The time bound is checked after a try fails, so a connection attempt that hangs rather than being refused can add psycopg's `connect_timeout` (130 s by default) to it. Still bounded.
- Roadmap: the M6 slice 1 row is Done (2026-12-10).
