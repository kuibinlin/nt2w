# WI-025: The stack is stopped and started again, and nothing is lost

- **Status:** In progress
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

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
