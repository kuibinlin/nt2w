# ADR-0013: Pipeline stages chain in the transaction that completes a job, run on a stream per stage in two worker roles, and wait without spending attempts when the cause lies outside the video

- **Status:** Accepted under delegation, 2026-12-08 — owner to confirm
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-017, under the owner's delegation; the owner confirms at hand-over
- **Closes:** none (builds on ADR-0005, ADR-0006 and ADR-0008; OD-01, OD-12 and OD-18 stay open)
- **Spec sections affected:** §17.1, §17.3, §17.5, §18.3, §19.9, §19.10 (no text changes: this records how they are met)

## Context

M3 slice 7 joins the stages: discovery queues `process_video` (WI-015), which downloads and transcribes in one job (ADR-0008); a transcript must be followed by its summary, and a summary by its notification deliveries (WI-022). §17.3 asks that a result and its successor commit together. §18.3 asks for separate queues per stage with their own concurrency, and §19.10 for a transcription image apart from the light backend image. Three things are not settled by the specification: how a worker receives only the jobs it can run, what a job does when the cause of its failure is outside the video and will last (a live stream, YouTube's bot check, a summary model the server lacks), and what an operator must provide before the heavy stages run.

## Options considered

| Option | For | Against |
|---|---|---|
| One stream; a worker leaves a job of a stage it does not run for another (WI-015's interim) | No change to the broker | A misdirected message waits for the redelivery interval (15 minutes) before another worker sees it; with two roles half the messages are misdirected |
| **A stream per stage, named from the job's stage; one receiver per stage in each worker (chosen)** | A worker reads only what it runs; each stage has its own concurrency; the dispatcher already reads the job's row | One more connection per stage; a stage with no worker running has messages nobody reads |
| Retry a waiting job with the usual backoff | Nothing new | Five attempts are spent in about an hour; a stream scheduled for tomorrow fails for good |
| **Postpone: give the job back without counting the attempt, due after a configured wait, failing once the job is older than a limit (chosen)** | Waits as long as the cause lasts, and never forever (FR-08) | A new outcome in the queue, and one more setting pair |
| One worker image and process for every stage | One service | PyTorch in every image; a summary waits behind a transcription |
| **Two roles of one entry point: `general` (no-op, discovery, summaries, deliveries) on the backend image, `transcription` (`process_video`) on the `asr` image behind a Compose profile (chosen)** | `make up` stays light; the stage that needs the models and FFmpeg is the only one that has them; the notification key never reaches the process that handles downloaded media | Two services to run for a full pipeline |

## Decision

- **Chaining.** Each stage's work returns a save function that the worker runs after the fencing check, in the transaction that marks the job succeeded: `process_video` stores the transcript and queues `summarise_video`; `summarise_video` stores the summary and queues the video's deliveries (`notifications.deliveries.enqueue_deliveries`). A video whose result exists already does no work again and only queues what follows; a video discovery finds again gets the deliveries it lacks (FR-08). The registrations live in `n2watch.worker_main`; the composed stages in `n2watch.pipeline`.
- **A stream per stage**, `n2watch:jobs:<stage>`. The dispatcher labels each message with its job's stage stream. Each stream keeps about `N2WATCH_JOB_STREAM_MAX_MESSAGES` messages (default 100 000, `MAXLEN ~`): a stage without a running worker has its messages re-armed at every redelivery interval, and Redis refuses all writes once full (`noeviction`). A message trimmed away is re-armed from PostgreSQL like a lost one.
- **Concurrency per stage:** `N2WATCH_TRANSCRIPTION_CONCURRENT_JOBS` (default 1: the models serve one call at a time) and `N2WATCH_SUMMARY_CONCURRENT_JOBS` (default 1).
- **Postponement.** Work raises `JobPostponed` for a live or upcoming stream, YouTube's bot check, or a summary model the server lacks (also logged as an error for the operator). The job returns to `retry_wait` with its attempt uncounted, due after between half and all of `N2WATCH_JOB_POSTPONE_MINUTES` (default 60), and fails for good once it is older than `N2WATCH_JOB_POSTPONE_MAX_HOURS` (default 168). Like every outcome it is fenced.
- **Start-up checks.** The transcription worker refuses to start, naming each missing thing, without both model revisions, the `asr/` model libraries (numpy, torch, transformers) or FFmpeg. The general worker without a summary model, or without the notification key, does not run that stage and logs why; those jobs wait in their streams.
- **Containers.** `backend/Dockerfile` builds `app` (default) and `asr` (the `asr/` environment, with Debian's FFmpeg, `HF_HOME=/models` on a named volume, non-root). Compose: `worker` (role `general`), `transcription-worker` behind the `asr` profile (`oom_score_adj: 500`, CPU and memory limits as settings), and `ollama` behind the `ollama` profile (0.40.21 pinned by digest, no published port, all capabilities dropped, `no-new-privileges`, models on a named volume).

### What the operator provides

1. **For transcription:** the 40-character commits of `Qwen/Qwen3-ASR-0.6B-hf` (or 1.7B) and `Qwen/Qwen3-ForcedAligner-0.6B-hf` in `N2WATCH_TRANSCRIPTION_MODEL_REVISION` and `N2WATCH_TRANSCRIPTION_ALIGNER_REVISION`; then `docker compose --profile asr up --build --detach --wait`. The first job downloads the weights from Hugging Face into the `model-cache` volume, so that container needs to reach Hugging Face once. `N2WATCH_TRANSCRIPTION_CPUS` and `N2WATCH_TRANSCRIPTION_MEMORY` (defaults 4 and 8G) are not measured; set them from the first benchmark (spec §16).
2. **For summaries:** `N2WATCH_SUMMARY_MODEL`, the Ollama tag with its quantisation (OD-12), and `N2WATCH_SUMMARY_CONTEXT_TOKENS` equal to the context the server gives that model (ADR-0006). Either start `--profile ollama` and run `docker compose exec ollama ollama pull <model>:<tag>` once, or point `N2WATCH_SUMMARY_BASE_URL` at an Ollama the operator runs elsewhere (for example natively on a Mac, whose GPU Docker cannot use). Restart `worker` after setting the model.
3. **For deliveries:** `N2WATCH_NOTIFICATION_KEY` (WI-016); `make install` writes one.
4. **A GPU** is not used by either container; a CUDA image is OD-18.

## Consequences

- A full pipeline needs `--profile asr`, and summaries need a model. Without them, discovery's jobs wait, unspent, in streams bounded in size; nothing fails.
- An operator who changes the summary model restarts the general worker; a stage is chosen at start-up, not per job.
- Ollama 0.40.21 tries to reach ollama.com when it starts (model recommendations, a cloud model list), even with no model pulled: observed on 2026-12-08 with networking off, where both requests failed and were logged as warnings and the server ran normally. An installation that must not reach the internet puts the service on a network without egress once the model is pulled.
- Debian's FFmpeg in the `asr` image is not pinned to a package version yet (`docs/dependency-baseline.md`); the image has not been built here.
- Trimming acknowledged entries (`XTRIM … ACKED`, ADR-0005) is still M6 slice 5; the bound above is a ceiling, not housekeeping.

## How we will know it was wrong

A stage whose messages are trimmed faster than its worker reads them (jobs re-armed again and again while a worker is idle), a postponed job that fails for good although its video became available within the limit, or a transcription container killed for memory at the default limits during the first benchmark.
