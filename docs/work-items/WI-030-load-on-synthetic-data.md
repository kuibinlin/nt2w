# WI-030: An operator can load a throwaway NT2W with 100 accounts and 5,000 subscriptions of synthetic data and read how it holds up

- **Status:** In progress
- **Milestone:** M6 (slice 5, the load part)
- **Requirements:** spec §12 (performance: paginated search and feeds), FR-02 (isolation under load), FR-12 and FR-13 (search), §17.3 (queue)
- **Spec sections:** §12, §17.6, §17.8 (the load-test gate), §17.9 (capacity model), §18.5
- **Depends on:** WI-008 (queue, no-op job), WI-018 (access rule, feed and videos), WI-020 (search and its plan measurement) · ADR-0020 (SLOs wait for the host) · OD-01 and the SLO part of OD-24 stay Open

## Outcome

`make load-test` starts a stack of its own, fills its database with a synthetic library the size the specification plans for (100 accounts, 5,000 subscriptions over about 1,500 channels), drives the feed, the videos list and search with many signed-in clients at once, checks every answer against the access rule, times a burst of jobs through the queue, prints the numbers and removes the stack. The numbers measured on the development machine are recorded, labelled as such: they describe this instance on synthetic data, not a deployment, and they are not SLOs (ADR-0020).

## In scope

- **A synthetic library**, written straight into PostgreSQL with `COPY`. Nothing contacts YouTube or any other outside service. The proportions follow §17.9's example and are chosen here (Approach).
- **Latency under concurrency** through the frontend's ingress, as a browser reaches the API: search for queries of 1 to 57 characters in English and Chinese, the feed, and the videos list (first and later pages), each at 10, 50 and 100 concurrent clients; p50, p95, p99 and the rate served.
- **Isolation under load:** every video in every answer checked against the seeded subscriptions; probes for another user's video and channel.
- **Queue lag:** a burst of no-op jobs written as `enqueue_job` writes them (job and outbox event), timed from the write to `succeeded`, with the stack's default single general worker.
- **`make load-test`**: its own Compose project (`nt2w-load-test`) and port (3906), torn down with its volumes whatever happens. Not part of `make check`, the stack test or CI.
- `docs/operations/load-test-results.md`: the measured numbers, the machine, Docker's resources and the date.
- Any performance or isolation fault the load exposes, fixed with a test.

## Out of scope

- **SLOs and the benchmark on the deployment host** (OD-01, OD-24's open part, ADR-0020): roadmap M6 slice 5's other half.
- ASR real-time factor, summary throughput and discovery against YouTube: they need real models and real channels (M3 slice 7's benchmark, OD-01).
- Per-client rate limits (WI-029). When they land, the load test's single client address will meet the search limit; see Follow-ups.
- A load-testing tool (Locust, k6): Python with the backend's own httpx2 and psycopg is enough for closed-loop clients and adds no dependency.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The harness seeds 100 active accounts and 5,000 subscriptions (about 5% paused) over 1,500 channels, with 30,000 videos, their transcripts, summaries and job history, into the throwaway stack only; nothing reaches YouTube or another outside service | manual (recorded) | `make load-test` prints the counts read back from the database; no scheduler runs, no job but the burst's no-op jobs is queued, and the run fails if any other job appears |
| C2 | Search latency p50, p95 and p99 is measured at 10, 50 and 100 concurrent clients for queries of 1, 2, 3, 5, 8, 14 and 57 characters, English and Chinese | manual (recorded) | The run's search table |
| C3 | Feed and videos-list latency p50, p95 and p99 is measured at the same concurrency, first page and later pages | manual (recorded) | The run's list table |
| C4 | Isolation holds under load: every video in every feed, list and search answer belongs to a channel its user follows with an enabled subscription; another user's video is 404 and its channel's marker word finds nothing; the user's own channel's marker finds its videos. One violation fails the run | manual (recorded), plus the existing AC-18 and access-rule tests | Checked on every answer during the run, not a sample |
| C5 | The queue lag of a 5,000-job burst (one per subscription, as a check of everyone's channels at the shared default time could queue) is measured from the write to `succeeded`: p50, p95, p99, the longest and the time to drain | manual (recorded) | The run's queue table |
| C6 | `make load-test` uses its own Compose project and port and removes its containers and volumes when it ends, failed or not; `make check` and CI do not run it | manual | Run it; `docker compose ls` and `docker volume ls` afterwards |
| C7 | The numbers are recorded with the machine, Docker's resources, the date and the conditions, labelled as a development machine and not SLOs | manual | `docs/operations/load-test-results.md` |
| C8 | A fault the load exposes is fixed with a test that fails without the fix | unit or integration | Named in Evidence, one per fault |

Failure cases: wrong user (C4, under concurrency) · a fault the harness itself would hide (it fails on any status other than the expected one, and on any job it did not queue).

## Approach

- **Where the harness runs.** In a container of the backend's own image, on the throwaway stack's network, like the browser test's Playwright. It reaches PostgreSQL directly to seed and to time the queue, and the frontend at `http://frontend:3000` to measure what a browser would meet, proxy included. Nothing new is installed, on the host or in an image: the image already has psycopg, httpx2 and the `nt2w` code the seed reuses (`join_texts`, the password hasher). The harness's files are mounted read-only.
- **Which services.** PostgreSQL, Redis, the migration, the API, the frontend, the dispatcher and one general worker: the default stack without the scheduler, whose checks would queue discovery jobs that ask YouTube about made-up channels.
- **The library.** 1,500 channels; each user follows 15 channels that give every channel at least one follower and 35 more drawn with weights falling with popularity, so popular channels are shared by many users: 5,000 subscriptions, about 5% of them paused. Each channel has 20 videos over the last 40 days (§17.9's 0.5 uploads a day). 90% have a transcript and a summary, 5% a transcript only, 5% are waiting for their job. A transcript is 150 segments (about 15,000 characters, a 20-minute video), English or Mandarin, from WI-020's vocabulary, so that the two measurements' corpora are alike. Job history as 40 days of the queue would leave: a `process_video` and `summarise_video` job per video, three discovery checks a day per channel, and a delivery per follower of each summarised video, each with its outbox event. Rare phrases are planted as in WI-020; each channel's titles hold a marker word (`chan0042`) that the isolation probes search for.
- **Clients.** Closed loop, no pause between requests, one signed-in account per client (clients beyond 100 reuse accounts). Each client picks search, feed or videos list in turn; a fixed duration per concurrency level. This is a stress far above 100 people reading, which is the point: the numbers say where the instance's limits are, not what a user will meet.
- **Queue lag.** After the HTTP phases, so that the two do not mix. One transaction writes 5,000 no-op jobs with their outbox events, as `enqueue_job` does; the lag of each is `finished_at − created_at`, both from PostgreSQL's clock.

## Steps

1. Work item.
2. The synthetic library and the seed.
3. The measurements and the isolation checks.
4. `scripts/load-test.sh` and `make load-test`.
5. Run; investigate anything slow or wrong; fix with tests.
6. Record the results; traceability; reviews.

## Progress

2026-12-10: work item written.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for gate checks
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty (`0001_initial`, ADR-0004)
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
