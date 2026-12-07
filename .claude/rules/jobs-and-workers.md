---
paths:
  - "backend/**/worker*/**"
  - "backend/**/jobs/**"
  - "backend/**/queue/**"
  - "backend/**/tasks/**"
  - "backend/**/outbox/**"
  - "backend/**/scheduler/**"
---

# Jobs, queue, workers and scheduler

Spec: FR-07, FR-08, sections 17.3, 17.4, 18.3 and 19.9. This is the part of the system where a small mistake silently repeats expensive work or loses it, so the rules are strict.

- **PostgreSQL is the truth; Redis is transport.** A job exists because a row says so. A message carries a job ID and version only: never a transcript, a credential or audio.
- **Job and outbox event are written in the same transaction as the state change** that caused them. Nothing is published to Redis from inside a business transaction.
- **One logical job per unit of work.** The job key (stage + video ID + configuration version, or its equivalent for discovery and delivery) is unique for active jobs, enforced by a constraint.
- **Claim atomically** (conditional update or `SELECT … FOR UPDATE SKIP LOCKED`), commit, then do the long work outside any transaction.
- **Every write by a worker checks its lease** (fencing token). A worker that lost its job must not be able to save a result, report progress or mark success.
- **Heartbeat does not depend on the work.** Inference and downloads block; the heartbeat runs where a blocked call cannot stop it.
- **Handlers are idempotent.** The first thing a handler does is check whether its result already exists; a duplicate delivery is a no-op. Acknowledge the broker only after the result is committed.
- **Result and next-stage event commit together**, so a stage can never be done without its successor being scheduled.
- **Stopping is not failing.** On SIGTERM a worker returns its job to the queue without using up an attempt.
- **Retries are bounded and classified.** Transient errors back off with jitter and honour `Retry-After`; permanent errors (private video, unsupported input) fail at once and are visible to administrators. Never loop forever.
- **External effects are at-least-once.** Do not write code or comments that promise exactly-once notification delivery.
- **The scheduler only triggers.** Schedules, next-run times and discovery watermarks live in PostgreSQL; a watermark advances only after discovery succeeded.

Tests for this area run against real PostgreSQL and Redis and include the failure cases: crash before commit, crash after commit, duplicate delivery, lost broker, lease expiry during a long job.
