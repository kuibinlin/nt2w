# ADR-0015: The scheduler is a small process whose tick runs under a PostgreSQL advisory lock, with schedules as rows; no APScheduler

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-019, under the owner's delegation ("use your own judgement"); the owner confirms at hand-over
- **Closes:** OD-06
- **Spec sections affected:** §2 (Scheduling row), §10 (`schedules`, `sync_history`), §11, §17.1, §17.4, §18 (APScheduler row)

## Context

FR-05 asks for per-user check times or intervals in the user's time zone, persisted across restarts, with no overlapping duplicate runs, and catch-up from a watermark after downtime. §17.4 recommends "one active APScheduler process for a recurring dispatch tick (default every 60 seconds)", with PostgreSQL holding the schedules, their next run and the watermarks, and calls the scheduler "a trigger, not authoritative state". It asks for a singleton lock so that two schedulers cannot both act. In that design APScheduler would only call one function every minute: the schedules, due times and claiming are NT2W's own rows and queries either way. The queue (ADR-0005) already runs long-lived asyncio processes with signal handling and a liveness file.

## Options considered

| Option | For | Against |
|---|---|---|
| A small process: an asyncio loop that ticks every 60 s; each tick is one transaction that first takes `pg_try_advisory_xact_lock` and skips the tick when another scheduler holds it (chosen) | No new dependency; the lock is released by PostgreSQL at commit, rollback or a lost connection, so a crashed scheduler never holds it; two schedulers are safe by construction and testable with two sessions; the loop is the dispatcher's pattern | A loop we own (about 30 lines); no cron expressions (not needed: daily times and intervals cover FR-05) |
| APScheduler 3.11 with an interval job calling the same tick | The spec's recommendation; well known | A dependency that does what `asyncio.wait_for` does; its own job store would be a second record of schedules (§17.4 says PostgreSQL is the truth), and without it a second scheduler still needs the advisory lock |
| APScheduler with one job per user schedule in its SQLAlchemy job store | Cron and time zones handled by the library | Schedules live in APScheduler's pickled rows, not ours: harder to query, to show on a page, to keep private, and to migrate; 4.x changes the store again |
| The tick inside the dispatcher process | No new container | Mixes two jobs in one process, and `jobs` (below the features) would have to call the scheduling feature |

## Decision

The scheduler is `python -m nt2w.scheduler_main`, one compose service from the backend image. Every `NT2W_SCHEDULER_TICK_SECONDS` (default 60) it runs one tick: a single transaction that takes the transaction-scoped advisory lock, claims due schedules, advances each past now, and writes the sync requests, runs, discovery jobs and outbox events for them, or, if another scheduler holds the lock, does nothing. Schedules are rows in `schedules`: daily check times in the user's time zone, or an interval in minutes, with `next_run_at`. Missed checks coalesce into one, which covers the gap from each subscription's watermark. Runs of different users on one channel share a discovery job when their windows are the same (every check on time has the same three-date lookback); a catch-up has a job of its own, so that its long walk cannot fail anyone else's check. A subscription whose first sync failed has its first sync started again at its user's next check.

## Consequences

- APScheduler is not installed; §2, §17.1, §17.4 and §18 say so.
- Two schedulers can run without harm (a second one idles), so a restart or an accidental replica never doubles runs; there is no leader to elect or fail over.
- A crash mid-tick rolls back everything it wrote; the next tick, a minute later, does it again.
- A tick is a short transaction: no YouTube is asked in it; discovery runs in the worker.
- DST: a daily time a clock change skips is read with the offset before the change, so London's skipped 01:30 runs at 02:30 BST; a time the change repeats runs once, at its first occurrence (unit-tested).
- Cron expressions, if ever wanted, would be a new kind of schedule row and a next-time function; nothing else changes.

## How we will know it was wrong

A tick takes longer than its interval at the deployment's size (the tick's duration is logged), or users ask for schedules that daily times and intervals cannot express.
