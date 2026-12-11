# Load test results on synthetic data

What `make load-test` measured (WI-030; spec §17.8's load-test gate, §17.9's capacity model). **These numbers describe one development machine running the default Compose stack on synthetic data. They are not SLOs and not a promise for any deployment** (ADR-0020): SLOs are set from a benchmark on the deployment host once it is chosen (OD-01).

How the test works, and why it is built this way: `docs/work-items/WI-030-load-on-synthetic-data.md`. To run it again: `make load-test` (about 15 minutes; it prints the same tables and keeps them in `.local/`).

**Run again on 2026-12-11** (WI-034), on the code after WI-032: no error, no isolation violation, 79.7 requests a second at 10 clients. The same Mac served about a third less than on 2026-12-09 that day, for the code before WI-032 too; the tables and the comparison are in `docs/operations/benchmark.md`, which sets the provisional SLOs from them.

## The run recorded here

- **When:** 2026-12-09, 17:11 to 17:21 UTC, on the code WI-030 hands over (both fixes below, the review's changes to the harness, and WI-029's limits merged).
- **Machine:** Apple M4 Max (`sysctl -n machdep.cpu.brand_string`), 16 cores, 64 GiB of memory, macOS 27.2.1.
- **Docker:** Rancher Desktop (moby, Docker Engine 29.9.2), its Linux VM given 12 CPUs and 47 GiB.
- **Containers, with the limits of `compose.yaml`:** PostgreSQL 19.0 (2 CPUs, 1 GiB), the API (1 CPU, 512 MiB), the frontend (1 CPU, 512 MiB), the dispatcher (1 CPU, 256 MiB), one general worker (1 CPU, 384 MiB), Redis (1 CPU, 512 MiB). No scheduler, transcription worker or summary model. PostgreSQL's own settings are the image's defaults.
- **The load generator** ran in a container of the backend's image on the stack's network, in the same VM, without a limit; it used 5% to 12% of a CPU.
- **Other work on the machine:** none in Docker. Sampled about every 12 seconds, the only containers running were the stack and the load generator. Other agents' test runs had used Docker earlier in the session, not during this run.
- **Settings changed from the defaults:** the per-account search limit (`NT2W_SEARCH_ACCOUNT_LIMIT`, 60 a minute) was raised to 10,000, because each client searches without pause; with the default, clients would mostly have measured `429`. Sign-in is not limited per client without a trusted proxy, so 100 accounts signing in from one address met no limit. The repository's `.env` is not read; everything else is at its default, the log level included (`INFO`, JSON).
- **Repeatability:** the two runs before this one, on the same code but for the harness (the feed's second page was not read then), served 103.3, 90.8 and 92.7 and 103.5, 92.1 and 90.4 requests a second at the three levels, against 117.0, 99.0 and 99.2 here. The feed's second page is a cheap request, which raises the rate. At 10 clients, the p50s of the operations both versions measured are within 90 ms of each other; the p95s of the common-word searches vary most, 1.3 to 2.1 s across the runs.

## The synthetic library

| Accounts | Subscriptions | Paused | Channels followed | Videos | Transcribed | Summaries | Segments | Jobs | Database |
|---|---|---|---|---|---|---|---|---|---|
| 100 | 5,000 | 246 | 1,500 | 30,000 | 28,511 | 27,010 | 4,276,650 | 323,822 | 1,921 MB |

Seeded with `COPY` and analysed (`VACUUM ANALYZE`) in 311 s. Each account follows 50 channels; every channel has at least one follower and popular ones many. 20 videos per channel over 40 days, half English and half Mandarin, 150 segments (about 15,000 characters) per transcript. The jobs are 40 days of history: discovery three times a day per channel, a transcription and a summary job per video, a delivery per follower.

## Requests

Closed loop through the frontend's ingress (`http://frontend:3000/api/…`), no pause between requests, 60 s per level, pages of 20 as the pages ask. Each client is signed in as its own account and cycles through search, feed (first page, then the second), videos list (first page, then up to two more), search again and an isolation probe; a search with results is followed by the first result's transcript. Search queries are drawn evenly from the list below. Milliseconds, measured by the client.

Mandarin is measured at one, two and five characters; the longer searches are English. Every search of three characters or more takes the same trigram path whatever its script.

No request was answered with an error at any level: no `5xx`, no search past its time limit (`503`), no `429`.

### 10 concurrent clients: 7,056 requests in 60 s, 117.0 a second

| Operation | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| feed, first page | 618 | 49 | 105 | 164 | 190 |
| feed, page 2 | 618 | 43 | 99 | 123 | 155 |
| videos, first page | 617 | 46 | 106 | 133 | 186 |
| videos, pages 2 and 3 | 1,234 | 51 | 107 | 124 | 184 |
| transcript of a result | 900 | 17 | 71 | 92 | 125 |
| probe: another channel's video (404) | 611 | 19 | 75 | 97 | 124 |
| search: 1 character, English (`a`) | 134 | 191 | 570 | 703 | 725 |
| search: 1 character, Mandarin (`的`) | 137 | 168 | 521 | 814 | 821 |
| search: 2 characters, rare (`zq`) | 136 | 74 | 170 | 208 | 252 |
| search: 2 characters, Mandarin (`政府`) | 139 | 91 | 184 | 213 | 243 |
| search: 3 characters, in nearly every video (`the`) | 137 | 525 | 1,376 | 1,682 | 1,709 |
| search: 5 characters, common word (`which`) | 146 | 600 | 1,276 | 1,663 | 1,717 |
| search: 5 characters, Mandarin, rare (`新加坡政府`) | 119 | 38 | 87 | 109 | 118 |
| search: 8 characters, a channel's marker (titles) | 1,222 | 78 | 187 | 215 | 301 |
| search: 14 characters, rare (`zebra crossing`) | 141 | 37 | 90 | 104 | 111 |
| search: 57 characters, rare (a planted sentence) | 147 | 47 | 102 | 128 | 191 |

### 50 concurrent clients: 6,033 requests in 61 s, 99.0 a second

| Operation | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| feed, first page | 536 | 317 | 918 | 1,794 | 2,216 |
| feed, page 2 | 536 | 287 | 720 | 1,001 | 1,982 |
| videos, first page | 529 | 308 | 874 | 1,194 | 1,627 |
| videos, pages 2 and 3 | 1,058 | 301 | 859 | 1,171 | 1,768 |
| transcript of a result | 771 | 279 | 804 | 1,487 | 2,128 |
| probe: another channel's video (404) | 512 | 225 | 702 | 1,017 | 1,598 |
| search: 1 character, English | 133 | 1,131 | 2,023 | 2,456 | 2,592 |
| search: 1 character, Mandarin | 123 | 1,142 | 2,048 | 2,362 | 2,529 |
| search: 2 characters, rare | 124 | 620 | 1,408 | 1,529 | 1,636 |
| search: 2 characters, Mandarin | 98 | 605 | 1,322 | 1,631 | 1,631 |
| search: 3 characters, in nearly every video | 122 | 1,318 | 2,218 | 2,542 | 2,665 |
| search: 5 characters, common word | 110 | 1,180 | 1,809 | 2,057 | 2,326 |
| search: 5 characters, Mandarin, rare | 125 | 568 | 1,315 | 1,621 | 1,904 |
| search: 8 characters, a channel's marker (titles) | 1,024 | 594 | 1,269 | 1,645 | 2,276 |
| search: 14 characters, rare | 109 | 500 | 1,142 | 1,940 | 2,394 |
| search: 57 characters, rare | 123 | 489 | 1,102 | 2,276 | 2,364 |

### 100 concurrent clients: 6,183 requests in 62 s, 99.2 a second

| Operation | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| feed, first page | 562 | 633 | 2,090 | 2,958 | 4,992 |
| feed, page 2 | 562 | 526 | 1,516 | 2,311 | 3,119 |
| videos, first page | 544 | 574 | 1,536 | 2,028 | 2,647 |
| videos, pages 2 and 3 | 1,088 | 577 | 1,582 | 2,487 | 3,675 |
| transcript of a result | 796 | 546 | 2,046 | 3,003 | 3,800 |
| probe: another channel's video (404) | 508 | 516 | 1,527 | 2,062 | 2,582 |
| search: 1 character, English | 128 | 1,909 | 3,516 | 4,364 | 5,929 |
| search: 1 character, Mandarin | 138 | 1,809 | 3,712 | 5,710 | 5,904 |
| search: 2 characters, rare | 115 | 1,322 | 3,122 | 3,264 | 3,521 |
| search: 2 characters, Mandarin | 123 | 1,427 | 2,898 | 3,961 | 4,333 |
| search: 3 characters, in nearly every video | 122 | 2,118 | 3,835 | 4,512 | 4,636 |
| search: 5 characters, common word | 125 | 2,030 | 3,610 | 3,918 | 4,321 |
| search: 5 characters, Mandarin, rare | 133 | 1,199 | 2,429 | 3,362 | 3,652 |
| search: 8 characters, a channel's marker (titles) | 1,016 | 1,279 | 2,752 | 3,745 | 6,233 |
| search: 14 characters, rare | 113 | 1,230 | 2,797 | 3,471 | 3,564 |
| search: 57 characters, rare | 110 | 1,303 | 2,815 | 3,737 | 3,877 |

### What limits it

PostgreSQL. In every sample of the three levels it used 183% to 203% of a CPU, its limit of 2; the API used 38% to 77% of its one CPU, the frontend 7% to 25%, Redis under 2%. Throughput is nearly flat from 10 clients (117 a second) to 100 (99 a second): beyond 10 clients, more clients only wait longer. The heaviest requests are searches for a common word of three characters or more (`the`, `which`), which the trigram index answers with most of the library, and searches of one character, which match within every one of the user's videos (Follow-ups in WI-030).

## Isolation under load

Every video in every feed, videos-list and search answer was checked against the account's own enabled subscriptions. Every client probed, half the time each, for a video and a channel marker of a channel it never followed and of one whose subscription it paused (where it has one), and for a marker of its own.

**234,950 videos checked, 1,631 probes, 0 violations.** No video of another account's channel or a paused subscription was shown or counted; every probe for another channel's video was answered `404`, every search for another channel's marker was empty, and every search for the account's own marker found it.

## Queue: a burst of 5,000 no-op jobs

Written in one transaction as `enqueue_job` writes them (a job and its outbox event each), the size of a check of every subscription at once. One general worker, the dispatcher's defaults. Milliseconds, from PostgreSQL's clock.

| Stretch | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| written to published (the dispatcher) | 5,000 | 27,136 | 52,206 | 54,385 | 54,385 |
| published to succeeded (the worker) | 5,000 | 102 | 189 | 200 | 296 |
| written to succeeded | 5,000 | 27,330 | 52,305 | 54,484 | 54,577 |

All 5,000 succeeded at their first attempt; the burst drained in about 55 s. The dispatcher publishes at most 100 events in each one-second pass (`PUBLISH_BATCH_SIZE`, `PASS_INTERVAL_SECONDS`), so the last of a burst of 5,000 waited 54.4 s to be published; once published, a no-op job is done in about 0.1 s. That ceiling, 100 jobs a second, is far above what the capacity model needs (750 videos a day), and discovery and transcription jobs take seconds to minutes each; see WI-030's Follow-ups.

## Before the two fixes

The first run (2026-12-09, 16:13 UTC, same machine and library, before WI-029's limits were merged) found two faults, both fixed in WI-030 with a test each:

| | First run, 10 clients | After the fixes, 10 clients |
|---|---|---|
| Requests a second | 7.8 | 117.0 |
| Feed, first page, p50 | 1,902 ms | 49 ms |
| Videos, first page, p50 | 1,705 ms | 46 ms |
| Search `a`, p50 | 4,812 ms (at the 5 s limit, where a search stops) | 191 ms |
| Search `zq`, p50 | 5,017 ms | 74 ms |

1. **Lists read the whole job history for each video.** The feed and the videos list show each video's state from its newest `process_video` job; no index served that lookup, so each of the 21 videos a page asks for (20 and one to know whether there is another page) read all 323,822 jobs. `EXPLAIN (ANALYZE)` on an idle database: 336 ms for the feed's query, 3.3 ms with an index on `processing_jobs (video_id, stage)`.
2. **Short searches scanned the whole library.** A search of one or two characters cannot use the trigram indexes; the query matched every video's text and kept the user's afterwards. On an idle database, `a` took 1,227 to 1,273 ms and `zq` 1,277 to 1,354 ms; matched only within the user's own videos, reached through their channels first, 40 to 54 ms and 16 to 17 ms.

At 100 clients the first run served 7.7 requests a second; the slowest requests took 30.0 s, the time the API waits for a free database connection before it gives up, and 50 or more requests were answered with an error (that version of the harness stopped counting at 50).
