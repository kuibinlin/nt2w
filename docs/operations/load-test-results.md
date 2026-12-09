# Load test results on synthetic data

What `make load-test` measured (WI-030; spec §17.8's load-test gate, §17.9's capacity model). **These numbers describe one development machine running the default Compose stack on synthetic data. They are not SLOs and not a promise for any deployment** (ADR-0020): SLOs are set from a benchmark on the deployment host once it is chosen (OD-01).

How the test works, and why it is built this way: `docs/work-items/WI-030-load-on-synthetic-data.md`. To run it again: `make load-test` (about 15 minutes; it prints the same tables and keeps them in `.local/`).

## The run recorded here

- **When:** 2026-12-09, 16:51 to 17:02 UTC, on branch `worktree-agent-a78be4a8016c45639` at commit `310e2b5` (after both fixes below, and with WI-029's limits merged).
- **Machine:** Apple M4 Max (`sysctl -n machdep.cpu.brand_string`), 16 cores, 64 GiB of memory, macOS 27.2.1.
- **Docker:** Rancher Desktop (moby, Docker Engine 29.9.2), its Linux VM given 12 CPUs and 47 GiB.
- **Containers, with the limits of `compose.yaml`:** PostgreSQL 19.0 (2 CPUs, 1 GiB), the API (1 CPU, 512 MiB), the frontend (1 CPU, 512 MiB), the dispatcher (1 CPU, 256 MiB), one general worker (1 CPU, 384 MiB), Redis (1 CPU, 512 MiB). No scheduler, transcription worker or summary model. PostgreSQL's own settings are the image's defaults.
- **The load generator** ran in a container of the backend's image on the stack's network, in the same VM, without a limit; it used about 9% of a CPU.
- **Other work on the machine:** none in Docker. Sampled every 10 seconds, the only containers running were the stack and the load generator. Other agents' test runs had used Docker earlier in the session, not during this run.
- **Settings changed from the defaults:** the per-account search limit (`NT2W_SEARCH_ACCOUNT_LIMIT`, 60 a minute) was raised to 10,000, because each client searches without pause; with the default, clients would mostly have measured `429`. Sign-in is not limited per client without a trusted proxy, so 100 accounts signing in from one address met no limit. Everything else at its default, the log level included (`INFO`, JSON).
- **Repeatability:** the run before this one, on the same code but for the seeded history's end, served 103.5, 92.1 and 90.4 requests a second at the three levels, against 103.3, 90.8 and 92.7 here.

## The synthetic library

| Accounts | Subscriptions | Paused | Channels followed | Videos | Transcribed | Summaries | Segments | Jobs | Database |
|---|---|---|---|---|---|---|---|---|---|
| 100 | 5,000 | 246 | 1,500 | 30,000 | 28,511 | 27,010 | 4,276,650 | 323,822 | 1,921 MB |

Seeded with `COPY` in 308 s, then analysed (`VACUUM ANALYZE`, not timed in this run). Each account follows 50 channels; every channel has at least one follower and popular ones many. 20 videos per channel over 40 days, half English and half Mandarin, 150 segments (about 15,000 characters) per transcript. The jobs are 40 days of history: discovery three times a day per channel, a transcription and a summary job per video, a delivery per follower.

## Requests

Closed loop through the frontend's ingress (`http://frontend:3000/api/…`), no pause between requests, 60 s per level, pages of 20 as the pages ask. Each client is signed in as its own account and cycles through search, feed, videos list (first page, then up to two more), search again and an isolation probe; a search with results is followed by the first result's transcript. Search queries are drawn evenly from the list below. Milliseconds, measured by the client.

No request was answered with an error at any level: no `5xx`, no search past its time limit (`503`), no `429`.

### 10 concurrent clients: 6,207 requests in 60 s, 103.3 a second

| Operation | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| feed, first page | 594 | 52 | 110 | 125 | 142 |
| videos, first page | 593 | 46 | 107 | 132 | 178 |
| videos, pages 2 and 3 | 1,186 | 51 | 105 | 117 | 177 |
| transcript of a result | 880 | 17 | 75 | 97 | 103 |
| probe: another channel's video (404) | 589 | 19 | 83 | 100 | 117 |
| search: 1 character, English (`a`) | 129 | 182 | 563 | 800 | 801 |
| search: 1 character, Mandarin (`的`) | 141 | 175 | 541 | 696 | 837 |
| search: 2 characters, rare (`zq`) | 127 | 82 | 179 | 223 | 227 |
| search: 2 characters, Mandarin (`政府`) | 119 | 98 | 194 | 224 | 240 |
| search: 3 characters, in nearly every video (`the`) | 124 | 611 | 1,912 | 2,203 | 2,252 |
| search: 5 characters, common word (`which`) | 137 | 605 | 2,131 | 2,605 | 2,616 |
| search: 5 characters, Mandarin, rare (`新加坡政府`) | 131 | 46 | 104 | 119 | 123 |
| search: 8 characters, a channel's marker (titles) | 1,178 | 76 | 193 | 255 | 307 |
| search: 14 characters, rare (`zebra crossing`) | 127 | 49 | 101 | 117 | 125 |
| search: 57 characters, rare (a planted sentence) | 152 | 54 | 101 | 127 | 170 |

### 50 concurrent clients: 5,583 requests in 61 s, 90.8 a second

| Operation | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| feed, first page | 543 | 353 | 845 | 1,260 | 1,731 |
| videos, first page | 542 | 366 | 832 | 1,169 | 1,771 |
| videos, pages 2 and 3 | 1,084 | 351 | 802 | 1,177 | 1,450 |
| transcript of a result | 786 | 294 | 898 | 1,480 | 1,693 |
| probe: another channel's video (404) | 514 | 284 | 699 | 937 | 1,084 |
| search: 1 character, English | 125 | 1,222 | 2,005 | 2,221 | 2,614 |
| search: 1 character, Mandarin | 122 | 1,151 | 1,902 | 2,115 | 2,218 |
| search: 2 characters, rare | 126 | 640 | 1,504 | 1,914 | 1,963 |
| search: 2 characters, Mandarin | 106 | 709 | 1,319 | 1,773 | 1,816 |
| search: 3 characters, in nearly every video | 133 | 1,321 | 2,099 | 2,390 | 2,401 |
| search: 5 characters, common word | 121 | 1,344 | 2,268 | 2,386 | 2,706 |
| search: 5 characters, Mandarin, rare | 113 | 606 | 1,044 | 1,289 | 1,506 |
| search: 8 characters, a channel's marker (titles) | 1,028 | 613 | 1,302 | 1,792 | 2,464 |
| search: 14 characters, rare | 112 | 546 | 1,400 | 1,812 | 1,918 |
| search: 57 characters, rare | 128 | 599 | 1,378 | 1,886 | 2,202 |

### 100 concurrent clients: 5,710 requests in 62 s, 92.7 a second

| Operation | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| feed, first page | 567 | 685 | 2,106 | 3,238 | 3,626 |
| videos, first page | 560 | 619 | 1,685 | 2,595 | 3,916 |
| videos, pages 2 and 3 | 1,120 | 637 | 1,708 | 2,456 | 3,481 |
| transcript of a result | 779 | 601 | 2,185 | 3,126 | 4,108 |
| probe: another channel's video (404) | 520 | 579 | 1,801 | 2,689 | 3,415 |
| search: 1 character, English | 127 | 1,858 | 3,715 | 4,614 | 4,707 |
| search: 1 character, Mandarin | 136 | 1,959 | 3,394 | 4,527 | 4,560 |
| search: 2 characters, rare | 125 | 1,390 | 3,606 | 4,004 | 4,457 |
| search: 2 characters, Mandarin | 122 | 1,429 | 3,011 | 3,841 | 3,861 |
| search: 3 characters, in nearly every video | 125 | 2,131 | 3,700 | 5,314 | 5,514 |
| search: 5 characters, common word | 109 | 2,085 | 3,764 | 4,395 | 5,242 |
| search: 5 characters, Mandarin, rare | 133 | 1,182 | 2,708 | 3,520 | 4,381 |
| search: 8 characters, a channel's marker (titles) | 1,040 | 1,299 | 2,779 | 3,710 | 6,311 |
| search: 14 characters, rare | 127 | 1,171 | 3,066 | 4,015 | 4,028 |
| search: 57 characters, rare | 120 | 1,300 | 3,069 | 3,545 | 5,214 |

### What limits it

PostgreSQL. In every 10-second sample of the three levels it used 185% to 202% of a CPU, its limit of 2; the API used 46% to 81% of its one CPU, the frontend 9% to 29%, Redis under 2%. Throughput is flat from 10 clients (103 a second) to 100 (93 a second): beyond 10 clients, more clients only wait longer. The heaviest requests are searches for a common word of three characters or more (`the`, `which`), which the trigram index answers with most of the library (Follow-ups in WI-030).

## Isolation under load

Every video in every feed, videos-list and search answer was checked against the account's own enabled subscriptions, and every client probed for a video and a channel marker of a channel it does not follow or has paused, and for a marker of its own.

**200,019 videos checked, 1,623 probes, 0 violations.** No video of another account's channel or a paused subscription was shown or counted; every probe for another channel's video was answered `404`, every search for another channel's marker was empty, and every search for the account's own marker found it.

## Queue: a burst of 5,000 no-op jobs

Written in one transaction as `enqueue_job` writes them (a job and its outbox event each), the size of a check of every subscription at once. One general worker, the dispatcher's defaults. Milliseconds, from PostgreSQL's clock.

| Stretch | Count | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|
| written to published (the dispatcher) | 5,000 | 27,425 | 52,535 | 54,724 | 54,724 |
| published to succeeded (the worker) | 5,000 | 103 | 190 | 202 | 244 |
| written to succeeded | 5,000 | 27,622 | 52,643 | 54,823 | 54,918 |

All 5,000 succeeded at their first attempt; the burst drained in about 55 s. The dispatcher publishes at most 100 events in each one-second pass (`PUBLISH_BATCH_SIZE`, `PASS_INTERVAL_SECONDS`), so a burst of 5,000 waits up to 50 s to be published; once published, a no-op job is done in about 0.1 s. That ceiling, 100 jobs a second, is far above what the capacity model needs (750 videos a day), and discovery and transcription jobs take seconds to minutes each; see WI-030's Follow-ups.

## Before the two fixes

The first run (2026-12-09, 16:13 UTC, same machine and library, before WI-029's limits were merged) found two faults, both fixed in WI-030 with a test each:

| | First run, 10 clients | After the fixes, 10 clients |
|---|---|---|
| Requests a second | 7.8 | 103.3 |
| Feed, first page, p50 | 1,902 ms | 52 ms |
| Videos, first page, p50 | 1,705 ms | 46 ms |
| Search `a`, p50 | 4,812 ms (at the 5 s limit, where a search stops) | 182 ms |
| Search `zq`, p50 | 5,017 ms | 82 ms |

1. **Lists read the whole job history for each video.** The feed and the videos list show each video's state from its newest `process_video` job; no index served that lookup, so each of the 20 videos on a page read all 323,822 jobs. `EXPLAIN (ANALYZE)` on an idle database: 336 ms for the feed's query, 3.3 ms with an index on `processing_jobs (video_id, stage)`.
2. **Short searches scanned the whole library.** A search of one or two characters cannot use the trigram indexes; the query matched every video's text and kept the user's afterwards. On an idle database, `a` took 1,227 to 1,273 ms and `zq` 1,277 to 1,354 ms; matched only within the user's own videos, reached through their channels first, 40 to 54 ms and 16 to 17 ms.

At 100 clients the first run served 7.7 requests a second; the slowest requests took 30.0 s, the time the API waits for a free database connection before it gives up, and 50 or more requests were answered with an error (that version of the harness stopped counting at 50).
