# WI-030: An operator can load a throwaway NT2W with 100 accounts and 5,000 subscriptions of synthetic data and read how it holds up

- **Status:** Done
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
- Rate limits themselves (WI-029). The load stack raises the per-account search limit to its highest, since its clients search without pause; the results say so.
- A load-testing tool (Locust, k6): Python with the backend's own httpx2 and psycopg is enough for closed-loop clients and adds no dependency.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The harness seeds 100 active accounts and 5,000 subscriptions (about 5% paused) over 1,500 channels, with 30,000 videos, their transcripts, summaries and job history, into the throwaway stack only; nothing reaches YouTube or another outside service | manual (recorded) | `make load-test` prints the counts read back from the database; no scheduler runs; the run fails if a worker claimed any job but the burst's no-op jobs |
| C2 | Search latency p50, p95 and p99 is measured at 10, 50 and 100 concurrent clients for queries of 1, 2, 3, 5, 8, 14 and 57 characters, English and Chinese | manual (recorded) | The run's search table |
| C3 | Feed and videos-list latency p50, p95 and p99 is measured at the same concurrency, first page and later pages | manual (recorded) | The run's list table |
| C4 | Isolation holds under load: every video in every feed, list and search answer belongs to a channel its user follows with an enabled subscription; another user's video is 404 and its channel's marker word finds nothing; the user's own channel's marker finds its videos. One violation fails the run | manual (recorded), plus the existing AC-18 and access-rule tests | Checked on every answer during the run, not a sample |
| C5 | The queue lag of a 5,000-job burst (one per subscription, as a check of everyone's channels at the shared default time could queue) is measured from the write to `succeeded`: p50, p95, p99, the longest and the time to drain | manual (recorded) | The run's queue table |
| C6 | `make load-test` uses its own Compose project and port and removes its containers and volumes when it ends, failed or not; `make check` and CI do not run it | manual | Run it; `docker compose ls` and `docker volume ls` afterwards |
| C7 | The numbers are recorded with the machine, Docker's resources, the date and the conditions, labelled as a development machine and not SLOs | manual | `docs/operations/load-test-results.md` |
| C8 | A fault the load exposes is fixed with a test that fails without the fix | unit or integration | Named in Evidence, one per fault |

Failure cases: wrong user (C4, under concurrency) · a fault the harness itself would hide: an answer other than the one expected is counted and printed per operation and status; a hidden video shown, a marker found or missed, or a job claimed that was not the burst's, fails the run.

## Approach

- **Where the harness runs.** In a container of the backend's own image, on the throwaway stack's network, like the browser test's Playwright. It reaches PostgreSQL directly to seed and to time the queue, and the frontend at `http://frontend:3000` to measure what a browser would meet, proxy included. Nothing new is installed, on the host or in an image: the image already has psycopg, httpx2 and the `nt2w` code the seed reuses (`join_texts`, the password hasher). The harness's files are mounted read-only.
- **Which services.** PostgreSQL, Redis, the migration, the API, the frontend, the dispatcher and one general worker: the default stack without the scheduler, whose checks would queue discovery jobs that ask YouTube about made-up channels. Compose is given an empty env file instead of the operator's `.env`, so that a summary model configured there (possibly on a server elsewhere) cannot turn on the summary stage (security review).
- **The library.** 1,500 channels; each user follows 15 channels that give every channel at least one follower and 35 more drawn with weights falling with popularity, so popular channels are shared by many users: 5,000 subscriptions, about 5% of them paused. Each channel has 20 videos over the last 40 days (§17.9's 0.5 uploads a day). 90% have a transcript and a summary, 5% a transcript only, 5% are waiting for their job. A transcript is 150 segments (about 15,000 characters, a 20-minute video), English or Mandarin, from WI-020's vocabulary, so that the two measurements' corpora are alike. Job history as 40 days of the queue would leave: a `process_video` and `summarise_video` job per video, three discovery checks a day per channel, and a delivery per follower of each summarised video, each with its outbox event. Rare phrases are planted as in WI-020; each channel's titles hold a marker word (`chan0042`) that the isolation probes search for.
- **Clients.** Closed loop, no pause between requests, one signed-in account per client. Each client cycles through search, feed (two pages), videos list (up to three pages), search and an isolation probe, and opens the first result's transcript after a search; a fixed duration per concurrency level. This is a stress far above 100 people reading, which is the point: the numbers say where the instance's limits are, not what a user will meet.
- **Queue lag.** After the HTTP phases, so that the two do not mix. One transaction writes 5,000 no-op jobs with their outbox events, as `enqueue_job` does; the lag of each is `finished_at − created_at`, both from PostgreSQL's clock, split at the event's `published_at` into the dispatcher's part and the worker's.
- **Rate limits.** WI-029 (merged during this item) limits searches to 60 a minute per account. The load stack sets `NT2W_SEARCH_ACCOUNT_LIMIT` to its highest, 10,000: the test measures what the instance serves, and closed-loop clients would otherwise mostly measure `429`. Sign-in has no per-client limit without a trusted proxy, so one address signing in 100 accounts is not refused.
- **Errors are measurements, violations are failures.** An answer other than the one expected (a search past its time limit, a `500`) is counted per operation and status and printed with its level; the run goes on. Anything the access rule forbids, or a job other than the burst's claimed by a worker (which could have asked YouTube for something), fails the run.
- **Fixes the load found** (Evidence): an index on `processing_jobs (video_id, stage)`, not partial, because a prepared statement's stage is a parameter that cannot prove a partial index's condition; and searches shorter than three characters, which no trigram index can serve, matched within the user's own videos (reached through their channels) rather than across the library and filtered afterwards. Three characters and more keep WI-020's trigram plan, which its C8 test holds.

## Steps

1. Work item.
2. The synthetic library and the seed.
3. The measurements and the isolation checks.
4. `scripts/load-test.sh` and `make load-test`.
5. Run; investigate anything slow or wrong; fix with tests.
6. Record the results; traceability; reviews.

## Progress

2026-12-10 (2026-12-09 UTC): all steps done. The first run served 7.8 requests a second at 10 clients: the lists read the whole job history for each video, and short searches scanned the whole library. Both fixed with tests (Evidence). `part-two` merged in (WI-026 to WI-029), the search limit raised in the load stack, and the guard against claimed jobs corrected: the seed had put the newest discovery checks at the run's own start, so they looked claimed during it. The final run passed every check; its numbers are in `docs/operations/load-test-results.md`. Security and change reviews done; their findings fixed (Evidence), and the load test run again on the code handed over: that run is the one recorded. In review.

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for gate checks
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added: the search change keeps the access rule in the query; AC-18 is tested for a short search too, and 200,019 videos under load were checked
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking: none added
- [x] No secret, credential or transcript text in logs, fixtures or commits: the load stack's passwords are random per run and reach the harness through the environment, not its command line
- [x] A schema change is in the migration and builds from empty (`0001_initial`, ADR-0004)
- [x] Specification, ADRs, open decisions and code agree: no SLO is set (ADR-0020)
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

### The load test

`make load-test` on 2026-12-09, 17:11 to 17:21 UTC, on the code handed over (the reviews' changes made, not yet committed when it ran; no code changed after it): exit 0, "Every check passed." The full tables, the machine (Apple M4 Max, 16 cores, 64 GiB; Rancher Desktop's VM with 12 CPUs and 47 GiB) and the conditions are in `docs/operations/load-test-results.md`. In short, on this machine with the default container limits:

- **C1:** 100 accounts, 5,000 subscriptions (246 paused) over 1,500 channels, 30,000 videos (28,511 transcribed, 27,010 summarised), 4,276,650 segments, 323,822 jobs; 1,921 MB; seeded and analysed in 311 s. No job but the burst's was claimed.
- **C2, C3:** 117.0 requests a second at 10 clients, 99.0 at 50, 99.2 at 100, with PostgreSQL at its 2-CPU limit throughout. At 10 clients, p95: feed 105 ms (page 2: 99), videos 106 ms (pages 2 and 3: 107), rare searches of 5 to 57 characters 87 to 102 ms, one-character searches 521 to 570 ms, common words of three or five characters 1,276 to 1,376 ms. At 100 clients, p95 1.5 to 2.1 s for lists and transcripts, 2.4 to 3.8 s for searches. No error at any level. C2 as measured: Mandarin at one, two and five characters, the longer lengths in English only; every search of three characters or more takes the same trigram path whatever its script, so this was judged enough (change review).
- **C4:** 234,950 videos in answers checked, 1,631 probes, 0 violations. Each probe asks, half the time each, for a channel the client never followed and for one it paused (change review: at first 88 of the 100 clients probed only paused channels).
- **C5:** 5,000 no-op jobs: written to succeeded p50 27.3 s, p95 52.3 s, p99 54.5 s, longest 54.6 s; published to succeeded p50 102 ms, p95 189 ms. The dispatcher's 100 events a pass is the ceiling.
- **C6:** nothing of `nt2w-load-test` was left after this run and the one before (`docker compose ls -a`, `docker volume ls`, `docker network ls`), nor after the first (`docker compose ps`, `docker volume ls`), which had failed in its last phase. `make check`, the stack test and CI do not name it.
- **C7:** `docs/operations/load-test-results.md`, headed as one development machine and not SLOs.
- **Contention:** sampled about every 12 seconds during the run, the only containers in Docker were the stack and the load generator.
- **Repeatability:** the two runs before, at `310e2b5` (the harness then read only the feed's first page), served 103.3, 90.8 and 92.7, and 103.5, 92.1 and 90.4 requests a second; at 10 clients, the p50s of the operations measured in both are within 90 ms of this run's. The run at `310e2b5` read the repository's `.env` as `make install` wrote it, with no summary model set; the script no longer reads it.

### C8: faults found and fixed

1. **The feed and the videos list read the whole job history for each video on the page.** `EXPLAIN (ANALYZE, BUFFERS)` on the seeded database: a sequential scan of `processing_jobs` (323,821 rows removed by its filter) once per row, 21 times: 336 ms for the feed's query, 314 ms for the videos list's, about 157,000 buffers each. With `ix_processing_jobs_video_id_stage`: 3.3 ms and 4.0 ms. Test: `backend/tests/integration/test_library_query_plans.py` (feed and videos; seen failing without the index).
2. **Searches of one or two characters matched every video's text and kept the user's afterwards.** On the seeded database, idle, two runs each: `a` 1,273 and 1,227 ms, `的` 1,234 and 1,249 ms, `zq` 1,277 and 1,354 ms, `政府` 1,459 and 1,432 ms; reaching the user's 940 videos through their channels first: 54 and 40 ms, 41 and 37 ms, 17 and 16 ms, 18 and 17 ms. Tests: `backend/tests/integration/search/test_query_plans.py::test_wi030_a_search_too_short_for_the_indexes_scans_only_the_users_videos` (the transcript is compared only on videos reached by `ix_videos_channel_id`; seen failing without the fix); `test_matching_in_the_database.py::test_wi030_a_search_too_short_for_the_indexes_finds_transcripts_titles_and_summaries` (one and two characters, English and Han); `test_search_access.py::test_ac18_a_search_too_short_for_the_indexes_also_finds_only_the_users_videos`.

At 10 clients, first run against final: 7.8 against 117.0 requests a second; feed p50 1,902 against 49 ms; `a` p50 4,812 against 191 ms.

### Reviews

- **Security reviewer:** one low finding. The load stack read the operator's `.env`, so a summary model configured there (possibly elsewhere) would have turned on the summary stage for the seeded waiting jobs. Fixed: Compose is given an empty env file (`--env-file /dev/null`); `docker compose --env-file /dev/null config` showed no summary model, the raised search limit, insecure cookies for plain HTTP, and port 3906 bound to 127.0.0.1.
- **Change reviewer:** ready after small fixes; it ran the four touched test files (39 passed) and checked the recorded numbers for consistency. Handled:
  - The short-search timings in the code comment and the test docstring disagreed with Evidence: numbers removed from both (they are history; Evidence keeps them) and the Follow-up corrected to 16 to 54 ms.
  - Most isolation probes asked only for paused channels: the probe now alternates between a channel never followed and a paused one.
  - The operator's `.env`: as the security finding above.
  - The dispatcher ceiling was given three ways: the measured figure everywhere.
  - `set -o pipefail` under `#!/bin/sh`: the script now runs under bash.
  - The short-search path is chosen by characters, not trigrams: a Follow-up.
  - The search pattern was built twice: built once and passed in.
  - "20 videos" against "21 times": 21, the page and one more.
  - The throwaway branch's name in the results document: removed.
  - Job rows built in two steps: one tuple each.
  - The feed's later pages were not measured (C3): the harness reads the feed's second page too. Mandarin only at one, two and five characters (C2): recorded under C2 above.

### Checks

`make check` after the reviews' changes (the last code change), 2026-12-09: exit 0. `289 files already formatted`; `All checks passed!`; `Contracts: 1 kept, 0 broken.`; `Success: no issues found in 289 source files`; `1621 passed in 211.05s`; frontend `Tests  239 passed (239)`; API types up to date. The same at `310e2b5`, before the reviews.

### Not verified

- Any deployment host, and any container limits but the defaults: the numbers describe this machine only.
- Real data: the text is synthetic, segments carry no word tokens (`[]`), and every video is 20 minutes long.
- Pages in a browser: the load goes through the frontend's proxy to the API, not through rendered pages.
- The scheduler, discovery, transcription, summaries and deliveries under load: none runs in the load stack.
- Behind a reverse proxy, with the per-client sign-in limit on.

## Follow-ups

- **SLOs and the benchmark on the deployment host** (OD-01, OD-24's open part, ADR-0020): run `make load-test` there, with the container limits the host will have, and set SLOs from it. Roadmap M6 slice 5 stays open for this.
- **Common words of three characters or more** (`the`, `which`): the trigram index finds most of the library and each candidate is then checked: about 180 ms on an idle database once cached, p95 1.3 to 2.1 s at 10 clients across the runs. Matching within the user's own videos, as short searches now do, took 16 to 54 ms for one and two characters (C8, fault 2); it was not measured for these words. Choosing per search (for example by the size of the user's own library) would help; WI-020's C8 keeps the trigram plan for three characters and more, so this is the owner's decision.
- **The dispatcher publishes at most 100 events a second** (one batch per one-second pass): the last of a burst of 5,000 jobs waited 54.4 s to be published. No stage needs more today; publishing until a batch comes back short would remove the ceiling if one ever does (ADR-0005's area, with a reliability review).
- **Finished jobs are kept for ever.** At this load the queue adds about 8,400 jobs and outbox events a day (three checks of 1,500 channels, 750 videos with their transcription, summary and deliveries): about 3 million a year. Nothing scans them now that the lists use the index, but the tables and dumps grow. A retention for finished jobs belongs with OD-23.
- **The short-search path is chosen by characters, not by trigrams.** A search of three characters or more made only of one- and two-character words (`a b`, `a.b`) probably gives pg_trgm no trigram and would scan the whole library, as short searches did before fault 2's fix. Not measured; choosing the path by `show_trgm` of the query, or by its longest word, would close it (change review).
- **PostgreSQL's limit of 2 CPUs and 1 GiB** is what limits throughput on this machine. Its size on the deployment host comes from the benchmark there.
- **The lists load each video's full transcript** (`select(Video)`), about 15,000 characters a row, which the response does not use. Not measured as a cost here; deferring the column is cheap if a measurement shows it matters.
- No specification edit is needed: §17.6 already asks for bounded scans of very short queries and for candidates to be found by the user's subscriptions first.
