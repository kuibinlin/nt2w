# ADR-0005: Jobs run from a PostgreSQL outbox through one Redis stream, under a two-minute lease, with five bounded attempts

- **Status:** Accepted (2026-12-08, under the owner's delegation; the owner may reopen)
- **Date:** 2026-12-08
- **Decided by:** owner (delegated to the agent's judgement in the WI-008 session)
- **Closes:** OD-11. Evidence for OD-05 (Taskiq with taskiq-redis's `RedisStreamBroker` and Redis 8), which is Confirmed on the strength of WI-008's gate tests
- **Spec sections affected:** §10 (`outbox_events`, `processing_jobs`), §17.1 (containers), §17.3, §18.3

## Context

Spec §17.3 and FR-08 ask for leases, heartbeats, fencing, bounded retries with backoff and jitter, and recovery after broker loss, but give no numbers (OD-11). WI-008 builds the queue reliability gate on a no-op job; every pipeline stage of M3 reuses its code and its settings. The stack also gains three containers §17.1 lists (`redis`, `dispatcher`, a `worker`), and infra rules ask an ADR for each new service. While writing the gate tests, two defaults of taskiq-redis 1.2.4 turned out to lose work after a Redis loss; they are recorded here because later stages inherit the fix. Evidence: `backend/tests/integration/jobs/` (WI-008), including checks that each test fails when the behaviour it guards is removed.

## Options considered

| Option | For | Against |
|---|---|---|
| Lease 120 s, heartbeat every 10 s (chosen) | Dongle's proven figures (§19.9): a job silent for two minutes is abandoned; twelve beats per lease, so a slow beat or two never loses it | A crashed job waits up to two minutes (plus the retry delay) before another worker takes it |
| A lease of 10 to 30 s | Faster takeover after a crash | One stall of the event loop or the database (a garbage-collection pause, a slow commit) loses a live job, and a transcription is then repeated |
| Five attempts; 60 s doubling to at most 3600 s, with jitter between half and all of the delay (chosen) | Rides out a network drop, a restart or a short YouTube refusal (waits of at most 1, 2, 4 and 8 minutes and at least half of each: 7.5 to 15 minutes in all) without hammering anyone; a crash loop ends after five tries | A longer outage fails the job; an administrator retries it (M6) |
| Unlimited attempts, or a fixed delay | Never gives up | Forbidden: retries must be bounded (FR-08); a fixed delay retries a whole batch at once |
| Redeliver an unanswered message after 900 s (chosen), for both the broker's pending-message reclaim and the outbox replay | Duplicates are harmless (the claim runs a job once), so the number only trades replay delay against extra messages; 15 minutes keeps a large backlog from being re-sent often | A message Redis lost is replayed after 15 minutes, not at once |
| Outbox row per job, re-armed for each delivery (chosen) | The outbox never grows faster than the jobs; "send this job again" is one update | Spec §10's `event_key` and `payload` are replaced: the job ID is both |
| Outbox row per publication | Keeps a history of sends | Grows without bound on retries and replays; the logs hold that history already |
| One stream and one worker for every job now (chosen) | The gate needs one job type; nothing to configure | §17.3 wants a stream and a worker per stage: added with the second stage (M3) |

## Decision

- **Settings** (`JobSettings` in `backend/src/n2watch/core/settings.py`, listed in `.env.example`), with these defaults and bounds:

  | Setting | Default | Bounds |
  |---|---|---|
  | `N2WATCH_JOB_LEASE_SECONDS` | 120 | 30 to 3600 |
  | `N2WATCH_JOB_HEARTBEAT_SECONDS` | 10 | 1 to 600, and at most a third of the lease |
  | `N2WATCH_JOB_MAX_ATTEMPTS` | 5 | 1 to 20; an expired lease counts as an attempt |
  | `N2WATCH_JOB_RETRY_BASE_SECONDS` | 60 | 1 to 3600 |
  | `N2WATCH_JOB_RETRY_MAX_SECONDS` | 3600 | 1 to 86400, and at least the base |
  | `N2WATCH_JOB_REDELIVERY_SECONDS` | 900 | 60 to 86400 |

  The same numbers apply to every stage until a stage shows it needs its own.
- **Design.** PostgreSQL decides; Redis only wakes a worker, and a message carries the job ID alone. `processing_jobs` holds the job, its status, attempts, fencing token, and the times it may run, was claimed, last beat, loses its lease and finished; one active job per key is a partial unique index. `outbox_events` holds one row per job: when it may be published and when Redis took it. A claim is one conditional update that increments the fencing token and the attempt; completion and failure lock the row and check the token. Lease times use PostgreSQL's clock.
- **Taskiq configuration.** The consumer group is created at the start of the stream (`consumer_id="0"`), because the default `$` skips every message published before the group exists, which after a Redis loss is every message sent since. The worker restarts Taskiq's receiver when it fails, so that its start-up declares the consumer group again after Redis comes back empty (`NOGROUP` otherwise ends the worker). Messages are acknowledged when the task has returned (`when_saved`, with no result backend), that is after the outcome is committed. A worker reads and reclaims one message at a time rather than taskiq-redis's 100, so that it holds only messages it has started and a restart strands none for the redelivery interval.
- **Containers.** `redis` (Redis 8.12.1 by digest, user `redis`, AOF every second, `noeviction` at 384 MB, a volume, a password from `.env` passed on standard input, no published port); `dispatcher` and `worker` (the backend image, non-root, health checks through a liveness file, 256 MB each).

## Consequences

- M3's stages add a stage name, a work function, and later a stream and worker service each; the claim, lease, heartbeat, fencing, retry and replay code is reused unchanged. A stage's result and its successor's outbox event commit in the transaction that calls `complete_job`.
- Taskiq acknowledges a message even when the task raised. Nothing depends on the acknowledgement: what runs again is decided by the job's row (retry time, expired lease, unanswered message). taskiq-redis reclaims a dead worker's pending messages only after a read that returned new ones; recovery does not depend on that either, and such messages are acknowledged when they are finally redelivered.
- A crashed job is retried after its lease expires (up to 120 s) plus the retry delay. A message Redis lost is replayed after 15 minutes.
- Still open, each with its slice: errors classified as permanent and `Retry-After` (M3 slice 3), SIGTERM without an attempt (AC-31, M3 slice 4), a stream per stage (M3), trimming acknowledged stream entries (`XTRIM … ACKED`; before the load test, M6 slice 5).
- Spec §10's `outbox_events` fields (`event_key`, `payload`, `status`) are replaced by `job_id`, `available_at`, `published_at`; the specification is updated to match.

## How we will know it was wrong

A real transcription loses its lease while still working (heartbeats delayed by a blocked event loop), which would show as repeated attempts with "lease expired"; jobs failing for good during outages shorter than an hour; or a Redis backlog large enough that 15-minute replays fill memory before the stream is trimmed.

## Amendment (2026-12-09; the owner's decision in the session that found it)

The `worker` container's memory limit is 384 MB, not 256 MB; `dispatcher` and `scheduler` keep 256 MB.

On 2026-12-09 the kernel killed the worker for memory at each discovery job that fell back from the RSS feed to yt-dlp (`oom` and exit 137; twelve restarts). Every kill also took the worker's other jobs with it, and each waited out its lease before its next attempt. Measured that day in the backend image with no limit, yt-dlp 2026.12.6, one channel, 18 video lookups:

| | Time | Peak memory of the container |
|---|---|---|
| Worker idle | | 106 MiB (115 MiB in the running stack) |
| One walk, as it was | 42 s | 444 MiB |
| One walk without YouTube's player code (`player_skip=js`), two runs | 32 s, 38 s | 151 MiB, 153 MiB |
| Four such walks at once, four channels | 17 s | 225 MiB |

Each lookup had run YouTube's player code in Deno, which a download needs and a listing does not. Four changes followed (`discovery/history.py`, `discovery/feed.py`):

- A lookup skips the player code. The 16 uploads found, their exact times, lengths and stream statuses were the same with and without it.
- A worker runs at most `N2WATCH_DISCOVERY_HISTORY_CONCURRENT_WALKS` walks at once (default 2, 1 to 10); the others wait their turn, holding their leases by heartbeat. Checks the feed answers are not limited.
- The feed is asked up to three times, a second apart, when YouTube answers with a server error: 10 of 28 requests got HTTP 503 that day, and the same request a second later usually got the feed.
- A video YouTube shows without a publication date fails the walk, where it used to be left out with a warning. Without the player code yt-dlp may one day return less, and a walk that leaves undated videos out would report a complete list with nothing in it. `backend/tests/live/youtube_history_walk.py`, run by hand after a yt-dlp upgrade, checks the date, the length and that the player code is not run. The cost: if YouTube ever showed one video without a date for good, every check that walks past it would fail until the code changed; no such video is known.

A walk adds about 45 MiB to the worker (151 less 106), so two at once come to about 205 MiB over the running stack's 115 MiB; with the fix, four channels listed through the limit of two peaked at 207 MiB in a container held to 384 MB. That is too close to 256 MB with summaries and deliveries in the same process; hence 384 MB. Single observations, not a benchmark: OD-24's benchmark may change the numbers.

A walk still looks up every video from the newest back to the window's start, between 1.5 and 2 s each. Reading only the videos near the window, by the approximate dates the tab's list can carry, is not built; it needs its own work item.
