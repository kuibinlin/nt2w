# WI-008: A job written to PostgreSQL is delivered through Redis and run exactly once to completion, through crashes, duplicate deliveries and the loss of Redis

- **Status:** In progress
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
- **Taskiq.** The worker uses Taskiq's `Receiver` and `RedisStreamBroker` with acknowledgement after the task returns (Taskiq's default, `when_saved`, with no result backend). Two settings differ from taskiq-redis's defaults, both found while writing the gate tests: the consumer group is created to read from the start of the stream (`consumer_id="0"`), because the default `$` silently skips every message published before the group exists, which after a Redis loss is every replayed job; and the worker's own loop restarts the receiver, declaring the group again, when Redis drops it. The broker's pending-message reclaim (`XAUTOCLAIM`) uses the same redelivery interval as the dispatcher's replay.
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

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check)
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty (in `0001_initial`, ADR-0004)
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (change-reviewer, reliability-reviewer); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
