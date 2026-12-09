# WI-008: A job written to PostgreSQL is delivered through Redis and run exactly once to completion, through crashes, duplicate deliveries and the loss of Redis

- **Status:** Done
- **Milestone:** M2 (slice 1, the queue reliability gate)
- **Requirements:** FR-07, FR-08
- **Spec sections:** §5, §10 (`outbox_events`, `processing_jobs`), §17.1, §17.3, §18, §18.1, §18.3, §19.9
- **Depends on:** WI-001, WI-002 · decisions OD-05 (Proposed; this item is its evidence), OD-11 (Open; decided here under the owner's delegation of 2026-12-08)

## Outcome

An operator who starts the stack gets three more containers, Redis, a dispatcher and a worker, and a job written to PostgreSQL runs to completion once, even when a worker is killed before or after it commits, when the same message arrives twice, or when Redis loses every message. The job used to prove it does nothing; the pipeline stages of M3 reuse the same claim, lease, heartbeat, fencing and retry code.

## In scope

- Pin taskiq, taskiq-redis and the redis client (spec §18, §18.1), the Redis 8 image by digest, and pytest-asyncio (§18.1; already in the baseline but never installed).
- Tables in `0001_initial` (ADR-0004): `processing_jobs` (job key, stage, status, attempts, fencing token, available, claimed, heartbeat, lease and finish times, last error) with one active job per key enforced by a partial unique index; `outbox_events` (one row per job: when it may be published and when it was).
- A `jobs` feature package:
  - enqueue: the job and its outbox event are added to the caller's transaction; a second enqueue of an active key adds nothing;
  - claim: one conditional update takes a lease, increments the fencing token and counts the attempt;
  - heartbeat: extends the lease on its own task, independent of the work, and cancels the work when the lease is lost;
  - complete and fail: refused unless the fencing token is still current; a failure retries with bounded exponential backoff and jitter, and fails for good after the last attempt;
  - dispatcher: publishes due outbox events to a Redis stream, reclaims jobs whose lease expired, and re-publishes jobs still waiting long after their message was sent (replay after broker loss);
  - worker: Taskiq's receiver on the `RedisStreamBroker`, acknowledging only after the job's outcome is committed, reconnecting and declaring its consumer group again after Redis is lost;
  - one job type, `noop`, that does nothing.
- Settings for the OD-11 numbers, typed and bounded, in `.env.example`, recorded in an ADR.
- Compose: `redis` (AOF, `noeviction`, a volume, a password from `.env`, non-root, no published port), `dispatcher` and `worker`, with health checks and limits. `make install` generates the Redis password like the database password.

## Out of scope

- Separate streams and worker containers per stage (§17.3, §18.3): with the second stage, M3. One stream carries every job here.
- Classifying errors as permanent, and honouring `Retry-After`: with the first stage that has such errors, M3 slice 3 (download). Every error counts as transient here, bounded by the attempt limit.
- SIGTERM returning the job without counting the attempt (AC-31): M3 slice 4. Here a stopped worker finishes the job it holds (a no-op finishes at once).
- Trimming the stream (`XTRIM … ACKED`, §17.3): before the load test, M6 slice 5; see Follow-ups.
- `video_id` on jobs, job keys built from a video and a configuration version, and the next-stage event committed with a result: with the first stage, M2 slice 3 and M3.
- The admin jobs page, metrics and alerts: M6 slice 2. Lease renewal for jobs longer than the broker's reclaim interval on real hardware: M3 (gate check in `docs/traceability.md`), though the heartbeat itself is tested here.
- The scheduler (OD-06): M2 slice 5.

## Criteria and test plan

Release-gate checks from `docs/traceability.md` and criteria local to this item. Integration tests run against real PostgreSQL and Redis from Testcontainers, on the images in `compose.yaml`.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| Gate: duplicate stream delivery | The same job delivered twice, to two workers at once, runs once; both messages are acknowledged | integration | Two workers on one consumer group; the job's message is published twice; the work runs once, attempts = 1, nothing left pending |
| Gate: crash before commit | A worker killed while running a job leaves its message unacknowledged; the job is reclaimed when its lease expires and finishes on the next attempt | integration | A worker in a child process takes the job and hangs; the test kills it with SIGKILL; the message is still pending; the lease is aged, the dispatcher reclaims and re-publishes, a second worker finishes it (attempts = 2) |
| Gate: crash after commit | A worker killed after committing but before acknowledging leaves a pending message; its redelivery is a no-op | integration | A child-process worker that stops before acknowledging; killed after the job succeeds; another worker claims the pending message from the broker and acknowledges it; attempts stay 1 |
| Gate: broker loss and outbox replay | After Redis loses all its data and connections, a job published before the loss is re-published from the outbox and finishes, and a job published after it is received (the consumer group is declared again, reading from the stream's start); while Redis cannot be reached, the outbox keeps the event pending | integration | `FLUSHALL` and `CLIENT KILL` on a running worker; enqueue and publish; age the lost event; both jobs succeed once. Publishing to an unreachable Redis leaves the event pending, and a later pass publishes it |
| C1 | One active job per key: enqueueing a key that has a queued, running or waiting job adds no job and no event; after it has finished, the key can be enqueued again | integration | Enqueue twice, in one transaction and in two; complete; enqueue again |
| C2 | A claim is atomic: two workers claiming the same job at once get one lease between them; a job that is finished, running or not yet due cannot be claimed | integration | Two concurrent sessions claim; claims on each other state |
| C3 | Fencing: once a job's lease has expired and another worker has claimed it, the first worker's heartbeat, completion and failure are refused, and its work is cancelled | integration | Claim, age the lease, reclaim, claim again; the first lease's writes raise or return lost; a running job whose lease is taken has its work cancelled and writes nothing |
| C4 | The heartbeat extends the lease while the work runs, on its own task | integration | Work that waits; the lease expiry moves forward |
| C5 | Retries are bounded: a failing job is retried after an exponential, jittered delay and fails for good after the configured number of attempts, with its last error recorded; a lease that expires counts as a failed attempt | unit + integration | The delay function at each attempt and its bounds; a job whose work always raises ends `failed` with attempts = the maximum |
| C6 | The OD-11 numbers are settings with defaults and bounds, checked at start-up; the Redis address is required by the worker and dispatcher only | unit | Defaults; out-of-range values and a heartbeat too long for the lease name the variable; a missing or non-Redis address names the variable |
| C7 | The stack runs Redis with AOF, `noeviction`, a password and no published port, and the dispatcher and worker as non-root containers with health checks; a no-op job enqueued in the running stack succeeds | manual, dated | Own Compose project on port 3908; inspect, enqueue, read the row |

Failure cases to test: duplicate (gate, C1, C2) · crash or interruption (gates, C3) · lost broker (gate) · bad configuration (C6).

## Approach

- **PostgreSQL decides; Redis only wakes a worker.** A message carries the job ID and nothing else. Every decision (may this job run, is it mine, is it done) is a conditional statement on the job's row. A message that arrives for a job that is finished, running under a live lease or not yet due is acknowledged and dropped; if that job later needs running, the database says so and the dispatcher publishes again. So Redis losing, duplicating or redelivering a message can delay a job but never run it twice at once or lose it.
- **Outbox.** `enqueue_job` adds the job and its outbox event to the caller's transaction; nothing talks to Redis inside it. One outbox row per job: a retry, a reclaim or a replay re-arms that row (sets when it may next be published) rather than adding another, so the outbox never grows faster than the jobs. Spec §10's `event_key` is therefore the job ID, and the payload is the job ID itself; the ADR records this.
- **Dispatcher.** One loop, once a second: reclaim expired leases, re-arm events of jobs still waiting long after publication, then publish due events with `SELECT … FOR UPDATE SKIP LOCKED`, marking each published only after Redis accepted it. More than one dispatcher is safe.
- **Lease and fencing.** A claim is one `UPDATE … WHERE status IN (queued, retry_wait) AND available_at <= now() RETURNING`, which increments the fencing token and the attempt. Completion and failure lock the row and check the token in the transaction that writes the outcome. Lease times use PostgreSQL's clock, so workers on different hosts cannot disagree; tests age a lease by moving its expiry into the past rather than waiting.
- **Taskiq.** The worker uses Taskiq's `Receiver` and `RedisStreamBroker` with acknowledgement after the task returns (Taskiq's default, `when_saved`, with no result backend). Two settings differ from taskiq-redis's defaults, both found while writing the gate tests: the consumer group is created to read from the start of the stream (`consumer_id="0"`), because the default `$` silently skips every message published before the group exists, which after a Redis loss is every replayed job; and the worker's own loop restarts the receiver, declaring the group again, when Redis drops it. The broker's pending-message reclaim (`XAUTOCLAIM`) uses the same redelivery interval as the dispatcher's replay. A worker reads and reclaims one message at a time (the defaults are 100), so it holds only messages it has started; otherwise a restart would strand the rest for the redelivery interval (reliability review).
- **Crashes are real.** The crash tests run a worker in a child process and kill it with SIGKILL, so no `finally` block or Taskiq cleanup runs.

## Steps

1. Work item; pin the dependencies; failing tests for the gate checks and C1 to C6.
2. Settings and the ADR for OD-11.
3. Tables in `0001_initial`; the service functions (enqueue, claim, heartbeat, complete, fail, reclaim, re-arm).
4. Broker, worker and dispatcher; the tests pass.
5. Compose, `.env.example`, `make install`; the stack check (C7).
6. Done check: reviews, traceability, OD-05 confirmed, roadmap.

## Progress

2026-12-08: started.

2026-12-08: all steps done; in review. The failure-case tests were written first and failed for want of the code (commit `90a295f`). Two taskiq-redis defaults were found wrong for this design by those tests and changed (ADR-0005). OD-05 is confirmed and OD-11 decided (ADR-0005), both under the owner's delegation. The branch was brought up to date by merging `m1-integration` (WI-004, WI-006, WI-007): the job tables are listed in `all_tables.py`, the duplicate migration helpers and schema test were folded into those of `m1-integration`, and the sign-in settings join the shared backend environment in `compose.yaml`. Not merged into `m1-integration`: that is the owner's.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] A schema change is in the migration and builds from empty (in `0001_initial`, ADR-0004)
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (change-reviewer, reliability-reviewer, and security-reviewer for the Redis password and compose); findings handled
- [x] What was not verified is stated

## Evidence

2026-12-08, macOS (Apple Silicon), Rancher Desktop.

- `make check` on the merged branch, after the last code change: Ruff "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken."; mypy "Success: no issues found in 65 source files"; pytest "294 passed"; Vitest "50 passed"; API types up to date; exit 0. Before the merge the job tests passed three runs in a row.
- Gate, duplicate delivery: `tests/integration/jobs/test_queue_gate.py`: `test_gate_one_job_published_three_times_to_two_workers_runs_once_and_all_are_acknowledged`, `test_gate_a_duplicate_arriving_while_the_job_runs_is_acknowledged_and_dropped`, `test_gate_a_worker_takes_from_the_stream_only_the_message_it_starts`.
- Gate, crash before and after commit: `test_gate_crash_before_commit_the_job_is_reclaimed_and_finished_on_the_next_attempt`, `test_gate_crash_after_commit_the_redelivered_message_is_a_no_op` (a child-process worker, `crashing_worker.py`, killed with SIGKILL).
- Gate, broker loss: `test_gate_broker_loss_jobs_lost_with_redis_are_replayed_from_the_outbox` (its own Redis; `FLUSHALL` and `CLIENT KILL`), `test_gate_while_redis_cannot_be_reached_the_outbox_keeps_the_event`. Also `test_gate_a_job_goes_from_the_outbox_through_redis_to_a_worker_and_succeeds_once`.
- C1: `tests/integration/jobs/test_job_lifecycle.py`: `test_c1_enqueue_writes_the_job_and_its_outbox_event_in_the_callers_transaction`, `test_c1_a_key_with_an_active_job_is_not_enqueued_again`, `test_c1_concurrent_enqueues_of_one_key_make_one_job`, `test_c1_a_finished_key_can_be_enqueued_again`.
- C2: `test_c2_two_workers_claiming_one_job_at_once_get_one_lease`, `test_c2_a_running_finished_or_unknown_job_cannot_be_claimed`, `test_c2_a_job_waiting_for_its_retry_cannot_be_claimed_early`.
- C3: `test_c3_a_stale_worker_cannot_write_after_its_job_was_reclaimed_and_claimed_again`, `test_c3_a_worker_whose_job_was_reclaimed_but_not_yet_claimed_cannot_write`, `test_c3_a_live_lease_is_not_reclaimed`; `tests/integration/jobs/test_worker.py`: `test_c3_work_is_cancelled_and_nothing_written_when_another_worker_takes_the_job`.
- C4: `test_c4_a_heartbeat_moves_the_lease_expiry_forward`; `test_worker.py`: `test_c4_the_heartbeat_extends_the_lease_while_the_work_runs`.
- C5: `tests/unit/jobs/test_retry_delay.py` (both tests); `test_c5_a_failed_attempt_waits_with_backoff_and_rearms_the_outbox_event`, `test_c5_the_last_attempt_fails_the_job_for_good`, `test_c5_an_expired_lease_counts_as_an_attempt_and_the_last_one_fails_the_job`; `test_worker.py`: `test_c5_a_job_whose_work_always_fails_ends_failed_after_the_last_attempt`. Replay: `test_an_event_long_unanswered_is_rearmed_only_while_its_job_waits`.
- C6: `tests/unit/test_job_settings.py` (seven tests, including `test_a_heartbeat_that_could_miss_the_lease_names_the_variable` and `test_the_api_settings_do_not_need_redis`).
- C7, manual, 2026-12-08, Compose project `nt2w-wi008` on port 3908 with throwaway passwords given inline (`--env-file /dev/null`). Before the merge: all six services healthy; users api 10001, frontend 1000, redis 999, dispatcher 10001, worker 10001; only the frontend published (127.0.0.1:3908); `redis-cli` without the password answers NOAUTH; `appendonly yes`, `appendfsync everysec`, `maxmemory 402653184`, `noeviction`; the Redis process's command line carries no password; a no-op job inserted with its outbox row reached `succeeded` with attempts 1 and token 1, logged "dispatch pass published=1" and "job succeeded"; `docker compose stop` ended worker, dispatcher and Redis with exit 0. After the merge, again: six services healthy, only the frontend published, a no-op job `succeeded` with attempts 1, token 1 and its event published; the project was removed with `down --volumes`.
- Mutation checks, each restored afterwards: the consumer group at `$` fails the broker-loss test; re-raising in the receiver loop fails it with NOGROUP; acknowledging when received fails both crash tests; dropping the fencing-token condition fails two C3 tests; the taskiq-redis read batch of 100 fails `test_gate_a_worker_takes_from_the_stream_only_the_message_it_starts` (3 pending, not 1).
- The `sed` of `make install` run on a scratch copy of `.env.example`: no `change-me` left, two random passwords.

### Reviews

- **security-reviewer.** One low finding: `.env` was created world-readable. Fixed: `make install` sets it to 600 (`492cba1`). A note for later milestones: `last_error` and logged exceptions could carry secrets or transcript text once real stages run (Follow-ups).
- **change-reviewer.** (1) The branch was behind `m1-integration`: merged. (2) The receiver's restart loop did not log why: fixed (`2bba6af`). (3) The work item was not yet updated: done here. (4) A duplicate-delivery test name claimed more than it proved: renamed, with a comment pointing to where the claim race is proven. (5) A crashed heartbeat was reported as "lost to another worker": now logged as a crash with its exception. (6) No `cancelled` status: deferred to the admin slice (Follow-ups).
- **reliability-reviewer.** The design held under every failure walk. (1) A worker read up to 100 messages but ran 10, stranding the rest after a restart: fixed, one message at a time, with a test that failed before the fix (`1909a47`). (2) Jobs still running when the receiver restarts after a Redis drop are no longer counted against the concurrency limit, and are cancelled at shutdown: deferred to M3 slice 4 with SIGTERM handling (AC-31). (3) Cancelling cannot stop work running in a thread: the `Work` docstring now says so (writes stay fenced); a cooperative stop is for M3 slice 4.

### Not verified

- `make stack-test` was not run: it uses the shared Compose project and port, which other work in progress was using. The isolated stack check above stands in for it.
- CI on GitHub: nothing was pushed.
- PostgreSQL unavailable while a job runs; Redis dropping while a job runs; SIGTERM in the middle of a job; Taskiq's own `XAUTOCLAIM` taking a message whose job is still running (the database refuses the claim, but no test drives it); jobs that run for minutes on real hardware.
- The ADR's acceptance rests on the owner's delegation as relayed by the coordinating session, not on the owner's own review.

## Follow-ups

- **Stream trimming** (`XTRIM … ACKED`, §17.3): acknowledged messages stay in the stream until then. M6 slice 5, before the load test.
- **Process-wide concurrency and tracked in-flight jobs across receiver restarts** (reliability finding 2), with SIGTERM returning the job without counting an attempt (AC-31): M3 slice 4.
- **A cooperative stop for work in a thread** (reliability finding 3), so that a stage whose lease is lost stops its inference or download: M3 slice 4.
- **Sanitised `last_error` and job logs** for the real stages, so that no secret or transcript text is stored or logged (security note): M3 to M5, with each stage.
- **A `cancelled` job status**, when an administrator can cancel a job: M6 slice 2.
- **Worker health from the receiver's state**, not only a Redis ping; and tests with PostgreSQL unavailable mid-job: with the stage workers, M3.
