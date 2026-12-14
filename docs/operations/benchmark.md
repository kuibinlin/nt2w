# Benchmark on the host, and the SLOs

How fast NT2W is on the host it runs on, and the service levels it promises there (WI-034; spec §12, §16, §17.9). **The host is the owner's Mac for now (ADR-0025): every figure here holds for that machine only.** On another host, measure again as "Measuring again" says, and set the SLOs again.

**Status of the SLOs:** set on 2026-12-11 under the owner's delegation, and confirmed by the owner the same day (OD-24).

## The host

- Apple M4 Max, 16 cores, 64 GiB of memory, macOS 27.2.1.
- The stack in Docker (Rancher Desktop, Docker Engine 29.9.2; its Linux VM has 12 CPUs and about 47 GiB), with the limits of `compose.yaml`: PostgreSQL 2 CPUs and 1 GiB, the API 1 CPU, one general worker 1 CPU.
- Outside Docker, on the Mac's GPU: one transcription worker (WI-023; Qwen3-ASR-0.6B and Qwen3-ForcedAligner-0.6B on `mps`, float32) and the summary model (WI-024; Ollama with `qwen3:4b-instruct`, context 8,192 tokens).

## Transcription and summaries

### Real videos, from the jobs table

`make pipeline-timings` on the owner's stack, 2026-12-11: every video the stack had processed, from 2026-12-10 00:41 to 2026-12-11 00:24 UTC. Seconds. *Transcribed* is the job's claim to its end: the download and the transcription together. *Speed* is the audio's length over that.

| Queued (UTC) | Language | Audio | Waited | Transcribed | Speed | Summarised | Found to summary |
|---|---|---|---|---|---|---|---|
| 2026-12-10 00:41 | none (no speech) | 65 | 1 | 17 | 3.7× | (failed; see below) | |
| 2026-12-10 00:41 | English | 82 | 28 | 13 | 6.4× | 5 | 47 |
| 2026-12-10 00:41 | English | 68 | 18 | 9 | 7.3× | 8 | 36 |
| 2026-12-10 00:41 | English | 86 | 41 | 13 | 6.8× | 6 | 60 |
| 2026-12-10 00:41 | English | 77 | 53 | 11 | 7.1× | 5 | 70 |
| 2026-12-11 00:23 | English | 207 | 1 | 36 | 5.7× | 12 | 49 |
| 2026-12-11 00:23 | English | 60 | 37 | 12 | 4.9× | 6 | 56 |
| 2026-12-11 00:24 | Mandarin | 1,954 | 162 | 147 | 13.3× | 17 | 326 |

- A clip of a minute or so took 9 to 13 s: the download and the start of the work cost seconds whatever the length, so a short video's speed is low and a long one shows the real rate.
- *Waited* is mostly the queue: one transcription worker takes one video at a time, so videos found together wait for each other. The Mandarin video's 162 s is not: a worker stopping handed it back at 00:26:08 without using an attempt (AC-31), and the next worker, started at 00:26:53, took it at once.
- **The Mandarin video, from the transcription worker's log:** the download took 13.6 s, loading the speech models 11.1 s (once for each worker started), and the 35 chunks 121.3 s: **about 16× real time** for the transcription alone, near the 18× measured on English.
- The video with no speech was found before the no-speech fix of WI-017's follow-up: its summary job failed then. Today such a video gets no summary job (FR-11).
- Every transcription succeeded at its first attempt.

### Earlier runs on the same Mac

- **Transcription, an hour of English** (WI-023, 2026-12-08, the owner's run): from the models being ready to the transcript built, 200.7 s for about an hour of audio, **about 18× real time** (the first half at about 20.6×). The download is not in this figure. The timestamps, checked by hand on YouTube, landed on the words (AC-09, English).
- **Transcription on the CPU instead of the GPU:** about 7.1× natively (WI-023), about 0.9× in a container with 4 CPUs (WI-017).
- **Summary calls** (WI-024, 2026-12-09): 9.3 s, 9.7 s and 10.0 s for prompts of 4,705, 4,058 and 4,225 tokens: the prompt read at about 870 to 920 tokens a second, the reply written at about 82. A long transcript takes one call per part, then one to combine them: two such videos took 77 s and 87 s in all.

### A second machine: Ubuntu with an NVIDIA GPU

The NVIDIA build (ADR-0026, WI-035) on its first GPU, the owner's home server, 2026-12-13 and 14. It is not the host the SLOs below are set for (ADR-0025); its figures show what the build does. It meets S6, and S7's bound for a long video on one video of 62 minutes.

- Ubuntu 24.04 with an NVIDIA GeForce RTX 3060 (12 GB), driver 620.73.04 (it reports CUDA 13.5), NVIDIA Container Toolkit 1.20.2-1. The machine's CPU and memory were not recorded.
- Everything in Docker, with `COMPOSE_FILE=compose.yaml:compose.nvidia.yaml` and both profiles, as the setup guide's section 4 says: one transcription worker (Qwen3-ASR-0.6B and Qwen3-ForcedAligner-0.6B) and Ollama with `qwen3:4b-instruct`. No other setting was recorded.

`make pipeline-timings`, 2026-12-14. Seconds.

| Queued (UTC) | Language | Audio | Waited | Transcribed | Speed | Summarised | Found to summary |
|---|---|---|---|---|---|---|---|
| 2026-12-13 14:56 | English | 3,152 | 1 | 181 | 17.4× | 19 | 1,057 * |
| 2026-12-13 14:56 | English | 2,383 | 221 | 131 | 18.2× | 18 | 1,080 * |
| 2026-12-13 14:56 | English | 1,331 | 410 | 75 | 17.8× | 65 | 1,024 * |
| 2026-12-13 14:56 | English | 1,118 | 484 | 77 | 14.5× | 14 | 1,038 * |
| 2026-12-13 14:56 | English | 947 | 352 | 57 | 16.6× | 5 | 1,085 * |
| 2026-12-13 14:56 | English | 712 | 182 | 39 | 18.1× | 5 | 1,062 * |
| 2026-12-14 01:13 | English | 3,721 | 1 | 189 | 19.7× | 74 | 263 |

- **Transcription, with the download, at 14.5× to 19.7× real time**, against 13.3× for the Mac's one long video measured the same way: the six videos found at 14:56, 2.7 hours of audio, took under 10 minutes of the worker's time. Every video succeeded at its first attempt.
- **An hour-long video from found to summary in 263 s (4.4 minutes)**, the first such video measured from start to end on any machine: 189 s to download and transcribe 62 minutes, then 74 s for a summary written in parts and combined.
- **\* Not a measure of the pipeline:** the summary model had not been pulled when these six videos were found, so their summaries waited until it was; all six were then stored within about a minute of each other. Why they ran when they did was not looked into. Writing each took 5 to 65 s.
- **On the GPU:** while transcribing, `nvidia-smi` showed the transcription worker holding 4,772 MiB of the 12,288, at 71% of the GPU (2026-12-13, 15:00 on the host's clock). The code loads both models on that one device, in bfloat16 on CUDA; the worker's log line that says so was not read. Whether Ollama ran on the GPU was not checked (`docker compose exec ollama ollama ps` shows it).
- **The timestamps:** the owner opened one of the long videos in NT2W on 2026-12-14 and clicked transcript lines and a search result; each jumped to the moment the words are spoken on YouTube (AC-09, English, on CUDA).

## Requests and the queue

`make load-test`, 2026-12-11, 02:23 to 02:37 UTC, on this branch's code: 100 accounts, 5,000 subscriptions, 30,000 videos and 4.3 million segments of synthetic data, each client signed in as its own account and asking without pause. How the test works: `docs/operations/load-test-results.md` and WI-030. The owner's own stack was running beside it, idle.

### 10 concurrent clients: 79.7 requests a second, no error

Milliseconds, measured by the client.

| Operation | p50 | p95 | p99 |
|---|---|---|---|
| feed, first page | 68 | 136 | 171 |
| feed, page 2 | 62 | 111 | 148 |
| videos, first page | 70 | 126 | 175 |
| videos, pages 2 and 3 | 71 | 124 | 170 |
| transcript of a result | 27 | 89 | 108 |
| another channel's video (404) | 27 | 94 | 134 |
| search: rare text of 5 to 57 characters, English or Mandarin | 47 to 66 | 107 to 128 | 144 to 167 |
| search: a channel's marker, in titles (8 characters) | 100 | 239 | 297 |
| search: 2 characters | 105 to 115 | 205 to 209 | 298 to 300 |
| search: 1 character, English or Mandarin | 228 to 245 | 729 to 799 | 849 to 898 |
| search: a common word (`the`, `which`) | 887 to 1,243 | 2,396 to 2,408 | 2,720 to 2,871 |

### More clients

| Clients | Requests a second | Feed, first page, p95 | Any search, worst p95 | Errors |
|---|---|---|---|---|
| 10 | 79.7 | 136 | 2,408 | 0 |
| 50 | 77.7 | 1,077 | 2,502 | 0 |
| 100 | 74.3 | 2,606 | 5,187 | 0 |

Past 10 clients, more clients only wait longer: PostgreSQL, at its limit of 2 CPUs, is what limits it (WI-030). Isolation under load: 173,525 videos in answers checked, 1,200 probes, 0 violations.

### The queue

A burst of 5,000 jobs (a check of every subscription at once): the last was published 55.3 s after it was written, since the dispatcher publishes at most 100 a second; once published, each was done in under 0.4 s. All 5,000 at the first attempt.

### Today's machine against the run of 2026-12-09

The same test on 2026-12-09 served 117 requests a second at 10 clients (`load-test-results.md`); today, 79.7. The code is not the cause: the code from before WI-032 (commit `5675355`), run straight after under the same conditions, served 69.8 a second and searched no faster, and seeding the library took 495 s and 509 s today against 311 s then, which involves no request at all. The cause was not found. One difference is known: on 2026-12-09 only the test's stack ran in Docker, while today the owner's own stack ran beside it in the same VM, idle, with the transcription worker and the summary model loaded on the Mac. Whatever the cause, the SLOs below are set from today's slower figures.

## What this Mac can carry

The capacity model's example (§17.9): 750 videos a day of 20 minutes, 250 hours of audio.

- **Transcription** at about 13× real time with the download (the one long video measured from start to end; 16× to 18× without the download): one worker transcribes about 13 hours of audio an hour, so 250 hours need about 19 hours of the Mac's day. The example fits only if the Mac is on and doing little else nearly all day.
- **Summaries** at 10 to 20 s for a video of up to half an hour: 750 a day take about 2 to 4 hours of the GPU.
- **Both share the GPU.** How much each slows the other has not been measured.
- **The owner and a few invited people** follow far fewer channels than the example. In the runs above, each check's videos were all summarised within 6 minutes of being found.

## The SLOs

Each holds for this Mac, at up to 10 people using NT2W at the same moment, a library the size of the load test's, and queues empty when a video is found. Each is checked again with the command named.

| # | Service level | Measured today | Checked with |
|---|---|---|---|
| S1 | Pages (feed, videos list, transcript) answer in **500 ms or less** for 95% of requests | p95 89 to 136 ms | `make load-test`, 10 clients |
| S2 | A search for a specific word or phrase (one that is not in most videos) answers in **1 s or less** for 95% of searches | p95 107 to 239 ms | `make load-test`, 10 clients |
| S3 | Any search answers in **4 s or less** for 95% of searches, and none runs past the 5 s limit (`NT2W_SEARCH_TIMEOUT_MS`), which answers `503` | worst p95 2,408 ms; no `503` | `make load-test`, 10 clients |
| S4 | No request fails with a server error under the load test | 0 errors at 10, 50 and 100 clients | `make load-test` |
| S5 | A burst of 5,000 jobs is all handed to the workers within **2 minutes** | 55.3 s | `make load-test`, the queue |
| S6 | A video of 30 minutes or more is downloaded and transcribed at **8× real time or faster** | 13.3× (one video, 32.6 min, Mandarin) | `make pipeline-timings`, *speed* |
| S7 | A video's summary is stored within **3 minutes** of the video being found for a video up to 5 minutes long, and within **15 minutes** for one up to an hour | 36 to 70 s (1 to 3.5 min); 326 s (32.6 min) | `make pipeline-timings`, *found to summary* |

- **No availability SLO:** the Mac sleeps and restarts (ADR-0025). While it is off nothing is checked; the next scheduled check catches up (FR-05).
- **S1 leaves out the video's own page:** the load test asks for it only as the isolation probe, which is answered `404` (p95 94 ms); its normal answer is not timed.
- **S6 rests on one video,** the only one of more than 3.5 minutes measured from start to end. Shorter videos run slower, since the download and the start cost seconds whatever the length (5× to 7× for a minute or so), so S6 starts at 30 minutes, where it was measured.
- **S7 for an hour-long video is partly an estimate:** the longest video measured from found to summary is 32.6 minutes (326 s); an hour transcribed in about 200 s without its download (WI-023). Twice the half hour is about 11 minutes, inside 15.

## Not measured

- On the Mac, a video longer than 33 minutes from found to summary (measured on the NVIDIA machine: 62 minutes in 263 s), and a download on its own.
- Transcription and summaries running at the same moment on the GPU, on either machine.
- On the NVIDIA machine: `make load-test`, a video of 5 minutes or less from found to summary (S7's first half), two transcription jobs at once (`NT2W_TRANSCRIPTION_CONCURRENT_JOBS`), Ollama's place on the GPU, and the 60-second chunk limit (spec §19.3).
- More than one transcription worker.
- Discovery against YouTube at the scale of the capacity model.
- Mandarin's alignment beyond the start of one video: the owner checked a time near the start of the Mandarin video above on 2026-12-11, and it landed on the words (AC-09).
- Qwen3-ASR-1.7B: only 0.6B, the default, was measured (OD-03 compares them).

## Measuring again

On the new host, with the limits it will have:

1. `make pipeline-timings`, with the stack up: the table of real videos above, for every video the stack has processed.
2. `make load-test`: the requests, isolation and the queue (about 15 minutes; Docker).
3. Set the SLOs again from the results.
