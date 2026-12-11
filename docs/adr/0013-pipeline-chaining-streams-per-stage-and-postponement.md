# ADR-0013: Pipeline stages chain in the transaction that completes a job, run on a stream per stage in two worker roles, and wait without spending attempts when the cause lies outside the video

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11. A GPU build for NVIDIA hosts was added later by ADR-0026; the model revisions and the summary model have defaults since ADR-0028
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-017, under the owner's delegation; the owner confirms at hand-over
- **Closes:** none (builds on ADR-0005, ADR-0006 and ADR-0008; OD-01, OD-12 and OD-18 stay open)
- **Spec sections affected:** §10 (`processing_jobs.postponed_since`), §17.3 (stream trimming may drop a message the outbox resends); §17.1, §17.5, §18.3, §19.9 and §19.10 are met as written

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

- **Chaining.** Each stage's work returns a save function that the worker runs after the fencing check, in the transaction that marks the job succeeded: `process_video` stores the transcript and queues `summarise_video`; `summarise_video` stores the summary and queues the video's deliveries (`notifications.deliveries.enqueue_deliveries`). A video whose result exists already does no work again and only queues what follows. A video discovery finds again gets what it lacks (`pipeline.rediscovery`, FR-08): a transcribed video without a summary gets its summary job again, up to three failed ones, and every video gets its missing deliveries. The registrations live in `nt2w.worker_main`; the composed stages in `nt2w.pipeline`.
- **A stream per stage**, `nt2w:jobs:<stage>`. The dispatcher labels each message with its job's stage stream. Each stream keeps about `NT2W_JOB_STREAM_MAX_MESSAGES` messages (default 100 000, `MAXLEN ~`): a stage without a running worker has its messages re-armed at every redelivery interval, and Redis refuses all writes once full (`noeviction`). A message trimmed away is re-armed from PostgreSQL like a lost one. This departs from §17.3's "trimming that never removes outstanding messages", which is amended: trimming may drop an unacknowledged message, and must never lose work.
- **A worker claims only jobs of its own stage**, so a message that reached the wrong stream leaves its job untouched.
- **Saving a result is tried again**, up to three times, when PostgreSQL ends the transaction for a passing reason (a deadlock, a lost connection): the result is in memory and the fencing check runs again.
- **Concurrency per stage:** `NT2W_TRANSCRIPTION_CONCURRENT_JOBS` (default 1: the models serve one call at a time) and `NT2W_SUMMARY_CONCURRENT_JOBS` (default 1).
- **Postponement.** Work raises `JobPostponed` for a live or upcoming stream, YouTube's bot check, or a summary model the server lacks (also logged as an error for the operator). The job returns to `retry_wait` with its attempt uncounted, due after between half and all of `NT2W_JOB_POSTPONE_MINUTES` (default 60), and fails for good once it has waited `NT2W_JOB_POSTPONE_MAX_HOURS` (default 168) since its first postponement (`postponed_since`), not since it was queued: a job that sat in a long queue has not yet waited for its cause. Like every outcome it is fenced.
- **Start-up checks.** The transcription worker refuses to start, naming each missing thing, without both model revisions, the `asr/` model libraries (numpy, torch, transformers) or FFmpeg. The general worker without a summary model, or without the notification key, does not run that stage and logs why; those jobs wait in their streams.
- **Containers.** `backend/Dockerfile` builds `app` (default) and `asr` (the `asr/` environment, with Debian's FFmpeg, `HF_HOME=/models` on a named volume, non-root). Compose: `worker` (role `general`), `transcription-worker` behind the `asr` profile (`oom_score_adj: 500`, CPU and memory limits as settings), and `ollama` behind the `ollama` profile (0.40.21 pinned by digest, no published port, on a network of its own that only `worker` joins, all capabilities dropped, `no-new-privileges`, models on a named volume). Ollama runs as the image's root user: its model folder would have to belong to another user, which a new named volume does not; its API has no login, hence the separate network, so that the transcription worker, which handles downloaded media, cannot reach it.

### What the operator provides

1. **For transcription:** the 40-character commits of `Qwen/Qwen3-ASR-0.6B-hf` (or 1.7B) and `Qwen/Qwen3-ForcedAligner-0.6B-hf` in `NT2W_TRANSCRIPTION_MODEL_REVISION` and `NT2W_TRANSCRIPTION_ALIGNER_REVISION`; then `docker compose --profile asr up --build --detach --wait`. The first job downloads the weights from Hugging Face into the `model-cache` volume, so that container needs to reach Hugging Face once. `NT2W_TRANSCRIPTION_CPUS` and `NT2W_TRANSCRIPTION_MEMORY` (defaults 4 and 16G) are set from the first benchmark (spec §16). The first default, 8G, was a guess: on 2026-12-08 the 0.6B model and the aligner in float32 on a CPU peaked at 11.9 GiB and the worker was killed for memory, so the default became 16G.
2. **For summaries:** `NT2W_SUMMARY_MODEL`, the Ollama tag with its quantisation (OD-12), and `NT2W_SUMMARY_CONTEXT_TOKENS` equal to the context the server gives that model (ADR-0006). Either start `--profile ollama` and run `docker compose exec ollama ollama pull <model>:<tag>` once, or point `NT2W_SUMMARY_BASE_URL` at an Ollama the operator runs elsewhere (for example natively on a Mac, whose GPU Docker cannot use). Restart `worker` after setting the model.
3. **For deliveries:** `NT2W_NOTIFICATION_KEY` (WI-016); `make install` writes one.
4. **A GPU** is not used by either container; a CUDA image is OD-18.

## Consequences

- A full pipeline needs `--profile asr`, and summaries need a model. Without them, discovery's jobs wait, unspent, in streams bounded in size; nothing fails.
- An operator who changes the summary model restarts the general worker; a stage is chosen at start-up, not per job.
- Ollama 0.40.21 tries to reach ollama.com when it starts (model recommendations, a cloud model list), even with no model pulled: observed on 2026-12-08 with networking off, where both requests failed and were logged as warnings and the server ran normally. An installation that must not reach the internet puts the service on a network without egress once the model is pulled.
- Debian's FFmpeg in the `asr` image is not pinned to a package version yet (`docs/dependency-baseline.md`); the image has not been built here.
- A model server that cannot be reached is retried like any outside error, so a long outage fails summary jobs; the next check that finds the video queues the summary again, three times at most. Postponing an unreachable server instead was not chosen: a server that never comes back would hold every summary for a week.
- Trimming acknowledged entries (`XTRIM … ACKED`, ADR-0005) is still M6 slice 5; the bound above is a ceiling, not housekeeping.

## How we will know it was wrong

A stage whose messages are trimmed faster than its worker reads them (jobs re-armed again and again while a worker is idle), a postponed job that fails for good although its video became available within the limit, or a transcription container killed for memory at the default limits during the first benchmark.
