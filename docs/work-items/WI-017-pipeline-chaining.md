# WI-017: A queued video becomes a transcript, a summary and its deliveries, each stage once, through the queue, with live streams and model outages waiting instead of failing

- **Status:** Done
- **Milestone:** M3 (slice 7, as far as it can go without real models or YouTube)
- **Requirements:** FR-07, FR-08, FR-09 (the worker), FR-11 (the summary job), FR-15 (deliveries queued with the summary)
- **Spec sections:** §5, §7, §10 (`processing_jobs.video_id`), §13 (AC-07, AC-08, AC-09), §17.1, §17.3, §17.5, §18.3, §18.4, §19.9, §19.10
- **Depends on:** WI-008 (queue), WI-011 (download), WI-012 (summary stage), WI-013 (transcript storage), WI-014 (transcription worker), WI-015 (discovery queues `process_video`), WI-022 (`enqueue_deliveries`) · decisions ADR-0005, ADR-0006, ADR-0008; ADR-0013 taken here under the owner's delegation; OD-01, OD-12 and OD-18 stay Open (no host, no model chosen, no CUDA image)

## Outcome

A `process_video` job, once queued, runs on a transcription worker that downloads, transcribes and stores the video's transcript, and in the same transaction queues the video's `summarise_video` job; a general worker then writes the summary with the configured local model and stores it, with the video's notification deliveries, in the transaction that completes that job. Repeating either job for a video that already has its result costs no download, no model and no summary call (AC-07). A live stream, a YouTube bot check or a summary model that is not installed makes the job wait, without using up its attempts, instead of failing. An operator starts the transcription worker and, if wanted, Ollama behind Compose profiles; the default stack stays light.

## In scope

- `nt2w.pipeline`, the stages that compose features (spec §17.3):
  - `transcription_stage.py`, the `process_video` job (moved from `asr/stage.py`, as ADR-0008 asked): finds the job's video; when its transcript is complete, only queues the summary; otherwise downloads and transcribes, and stores the transcript (only while none is complete) with the summary job;
  - `summary_stage.py`, the `summarise_video` job: reads the completed transcript, reuses a stored summary or writes one outside any transaction under the heartbeat, and stores it with the job's success; `next_after_summary` queues the video's deliveries (WI-022) in that transaction, also when the summary is reused;
  - error classes: an alignment failure or a refused download fails at once; a live, upcoming or post-live stream and a bot check are postponed; `ChatModelNotReady` is postponed and logged as an error; `ChatModelFailed`, `SummaryImpossible` and a missing transcript fail at once; other errors are retried.
- `nt2w.worker_main`, the one registry (WI-015's): roles `general` (no-op, discovery, deliveries, summaries) and `transcription` (`process_video`), each stage on its own stream with its own concurrency; start-up checks (the transcription worker refuses to start without the model revisions, the `asr/` packages or FFmpeg, naming each; the general worker without a summary model or notification key runs no such jobs and says so); the transcription worker sweeps abandoned job folders. Discovery hands each saved video to `pipeline.rediscovery.queue_what_is_missing`: a transcribed video without a summary gets its summary job again (up to three failed ones, FR-08 row 3), and every video gets the deliveries it lacks (FR-08 row 4).
- Small, general extensions of `nt2w.jobs`: the lease carries the job's video; a stream per stage, chosen by the dispatcher from the job's stage (§18.3), each bounded in length; a worker runs a list of stages each with its own concurrency; `JobPostponed`, an outcome that waits without spending an attempt, bounded by the job's age.
- `videos.transcripts`: reading a video's state for the pipeline; storing a transcript only while none is complete (WI-013's follow-up).
- Containers: an `asr` target in `backend/Dockerfile` (the `asr/` environment and Debian's FFmpeg); a `transcription-worker` service behind the `asr` profile; an `ollama` service behind the `ollama` profile, pinned by digest; summary, download, transcription, postponement, stream and concurrency settings passed to the job processes; the stack test checks the profiles' images and health checks without building them.
- ADR-0013 (chaining, streams, postponement, roles, the operator's part); settings in `.env.example`.

## Out of scope

- Discovery queueing `process_video` (WI-015) and its one-job-per-video index; sending deliveries (WI-022); the admin jobs page showing postponed and failed jobs (M6 slice 2); explicit reprocessing (FR-08, administrative); a failed-summary state and a user-facing failure reason in the library (follow-ups).
- Running the real models or Ollama, downloading weights, pinning the model revisions, choosing the summary model (OD-12): not possible on this machine (no network). AC-09 and the first benchmark are therefore **not verified**; the steps an operator runs are below.
- Building the `asr` image (it installs PyTorch); a CUDA image (OD-18); the host (OD-01).
- Trimming acknowledged stream entries (M6 slice 5); progress writes (M6 slice 2).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-07 | A repeated job for a video that already has its result does no expensive work: no download or model load for a complete transcript, no chat-model call for a stored summary; only what is missing is made | integration | `test_pipeline_end_to_end.py`: `test_ac07_repeating_any_stage_of_a_processed_video_does_no_work_again` (rediscovery queues no second `process_video` and gives only a new follower a delivery; duplicate messages run nothing; a second summary job reuses the stored summary and gives the newest follower a delivery; one download, three recognitions, one model call); `test_summary_stage.py`: `test_ac07_a_stored_summary_is_reused_without_calling_the_model`; `test_transcription_stage.py`: `test_c1_a_video_with_a_complete_transcript_is_not_downloaded_and_its_summary_is_queued` |
| AC-08 | When the summary fails after transcription, only the summary is retried; the transcript stays as it was | integration | `test_summary_stage.py`: `test_ac08_a_model_that_cannot_be_reached_retries_the_summary_only`; `test_pipeline_end_to_end.py`: `test_ac08_a_failing_download_and_a_failing_model_each_retry_only_their_own_stage` |
| AC-09 | English and Mandarin sample videos give original-language, aligned transcripts | manual | **Not verified** (no models, no YouTube): steps under "Not verified" |
| C1 | The transcription job stores its transcript and queues the video's summary job (with its outbox event) in the transaction that completes it; a lost lease commits neither; a video whose transcript is complete is not downloaded, and its summary job is queued | integration | `test_transcription_stage.py` (`test_c3_a_downloaded_video_…`, `test_c2_a_job_taken_away_mid_inference_…`, `test_c1_a_video_with_a_complete_transcript_…`); `test_transcripts.py`: `test_wi017_c1_a_first_transcript_is_stored_and_a_complete_one_is_kept` |
| C2 | The summary job writes the summary outside any transaction while the heartbeat keeps the lease, and stores it, with the video's deliveries, with its success; a lost lease stores nothing; a stored summary is reused without calling the model | integration | `test_summary_stage.py` (`test_c2_…`); deliveries: `test_pipeline_end_to_end.py`: `test_c7_…` |
| C3 | Errors by class: an alignment failure, a refused download, `ChatModelFailed`, `SummaryImpossible` and a missing transcript fail at once; a live or upcoming stream, a bot check and `ChatModelNotReady` postpone the job; other errors are retried | integration | `test_transcription_stage.py`: `test_c3_a_refused_download_fails_at_once_a_transient_one_is_retried_and_a_live_one_waits`, `test_ac23_…`; `test_summary_stage.py`: `test_c3_…` |
| C4 | A postponed job waits without using an attempt, its message re-armed for when it is due; a job older than the limit fails instead; the postponement is fenced | integration | `test_job_lifecycle.py`: `test_wi017_c4_…`; `test_worker.py`: `test_wi017_c4_work_that_postpones_its_job_uses_no_attempt` |
| C5 | The dispatcher sends each job to its stage's stream; a worker reads only its stages' streams, each with its own number of jobs at once; a stream nobody reads stays bounded | integration | `test_streams.py`; `test_stages.py`: `test_c10_…` (rewritten for streams) |
| C6 | Start-up: the transcription worker refuses to start without the model revisions, the `asr/` packages or FFmpeg, naming each; the general worker without a summary model runs no summaries; discovery passes saved videos to `queue_what_is_missing` | unit | `tests/unit/test_worker_main.py` |
| C9 | A video found again: a transcribed one without a summary gets its summary job back, up to three failed ones, never twice at once; review fixes: a worker claims only its stage's jobs; a postponed job's wait counts from its first postponement; a save ended by a deadlock is tried again without redoing the work | integration | `test_rediscovery.py`; `test_stages.py`: `test_c10_a_message_on_the_wrong_stream_leaves_the_job_untouched`; `test_job_lifecycle.py`: `test_wi017_c4_a_job_that_was_queued_long_ago_…`; `test_worker.py`: `test_wi017_a_save_ended_by_a_deadlock_…` |
| C7 | One discovered video goes to a stored transcript, a stored summary and a pending delivery with its `delivery` job, through the real dispatcher, Redis streams and both workers, with a fake YouTube, fake speech models and a fake chat model; a worker that stops beating mid-job is replaced | integration | `test_pipeline_end_to_end.py`: `test_c7_a_discovered_video_is_transcribed_and_summarised_once_through_the_queue`, `test_c7_a_transcription_job_whose_worker_stopped_beating_is_done_by_another_worker` |
| C8 | `make up` and `make stack-test` build neither the `asr` image nor Ollama; the profiles' services are valid Compose, pinned and health-checked | stack test | `make stack-test` (C6 step now reads `--profile asr --profile ollama`); `docker build --check --target asr` |

Failure cases to test: crash or interruption (lost lease before the commit, a stopping worker) · duplicate (a repeated job for a finished video, a stored summary) · bad configuration (no revisions, no packages, no summary model) · outside failures (model unavailable, not ready, failed; live stream; bot check).

## Approach

- **Results and their successor commit together** (spec §17.3). The transcription job's save function stores the transcript and enqueues `summarise_video` with the job's video; `run_job` runs it after the fencing check, in the transaction that completes the job.
- **A stream per stage** (§18.3, ADR-0005's deferred item). Taskiq-redis's broker publishes to the stream a message's `queue_name` label names, so the dispatcher, which already reads each job's row, labels the message with its stage's stream. A worker process runs one receiver per stage, so a slow stage (one transcription at a time) never holds back another.
- **Waiting is not failing.** A live stream, a bot check or a model that is not installed is not the video's fault and will last; retrying with backoff would spend the five attempts in minutes. `JobPostponed` gives the job back with its attempt uncounted, due after a configured wait with jitter, and fails it for good once the job is older than a configured age, so nothing waits forever (FR-08).
- **The pipeline is the composition.** Features (asr, download, summaries, videos, jobs) know nothing of each other; `pipeline` imports them. The import layers put the shared building blocks (download, jobs, videos) below the features, as WI-015 does, instead of listing exceptions.

## Steps

1. Work item, roadmap.
2. Jobs: the job's video, a stream per stage, stages with their own concurrency, `JobPostponed`.
3. Videos: title, processing state, storing only a first transcript.
4. Pipeline: the transcription job moved, the summary job, worker roles and start-up checks.
5. End-to-end test with fakes.
6. Containers and settings; ADR-0013.
7. Merges of m1-integration (WI-015, WI-016, WI-018 to WI-022); deliveries wired.
8. Done check.

## Progress

2026-12-08: started; built; merged m1-integration three times; in review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done. Still open: AC-09 for Mandarin (`docs/traceability.md`) and the first benchmark.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria, except AC-09 (not verified, stated)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (Ollama is spec-listed and pinned by digest; Debian's FFmpeg is not yet pinned to a package version, stated)
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] A schema change is in the migration and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Not verified

- **AC-09 and the first benchmark.** No model weights and no YouTube on this machine. The steps an operator runs:
  1. Put the two revisions in `.env` (`NT2W_TRANSCRIPTION_MODEL_REVISION`, `NT2W_TRANSCRIPTION_ALIGNER_REVISION`, the commits of the `-hf` repositories) and run `docker compose --profile asr up --build --detach --wait`. Note the built image's FFmpeg: `docker compose run --rm transcription-worker dpkg-query -W ffmpeg`.
  2. Follow, as a test user, one channel with a recent English video and one with a recent Mandarin video (the owner chooses them; the first sync covers the last three dates).
  3. When each video's page shows "summarising" or "ready", open its transcript: the language is the spoken one, the segments read as sentences, and the jump link of three segments (start, middle, end) lands on the words shown.
  4. Record for the benchmark: device, model size, wall time per minute of audio from the job's `claimed_at` and `finished_at`, the container's peak memory (`docker stats`), and set `NT2W_TRANSCRIPTION_MEMORY` and `NT2W_TRANSCRIPTION_CPUS` from them.
  5. For summaries: choose the model (OD-12), set `NT2W_SUMMARY_MODEL` and `NT2W_SUMMARY_CONTEXT_TOKENS`, pull it (`--profile ollama`, then `docker compose exec ollama ollama pull <model>:<tag>`), restart `worker`, and record the time per summary.
- **The `asr` image has not been built** (it installs PyTorch). `docker build --check --target asr` passes; the first build is step 1 above.
- **SIGTERM through Compose** for a transcription in progress (AC-31 in the stack) needs that image.

## Evidence

Run in this session, 2026-12-08, on commit 74cd3ee (the last code change; later commits are documents):

- `make check`: exit 0. Ruff "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken."; mypy "Success: no issues found in 236 source files"; pytest "1381 passed"; Vitest "Test Files 20 passed (20)", "Tests 205 passed (205)".
- `make stack-test`: "stack-test passed" (C1, WI-006 C9, C4, C5, C6; C6 now also checks the `asr` and `ollama` profiles' images and health checks without building them).
- `docker build --check --target asr --build-context asr-project=./asr backend`: "Check complete, no warnings found." The default `app` target builds without the `asr-project` context.
- Ollama 0.40.21 started offline with all capabilities dropped and `no-new-privileges`; `ollama list` answered within about a second (no model).
- Mutation checks, each caught by a failing test, then reverted: no summary job queued with the transcript; a stored summary not reused; deliveries not queued with the summary; deliveries not queued when a summary is reused; discovery's callback not called; no stream bound; claims not checking the stage; no rediscovery bound; rediscovery not queueing the summary; no save retry.
- Reviews: change-reviewer, reliability-reviewer and security-reviewer, on `git diff m1-integration HEAD`. Handled: the stage guard in the claim (C10's original assertion restored), the publish-only broker, one concurrency value per stage, the start-up test made independent of installed packages, the trimming departure recorded in §17.3 and ADR-0013, summaries queued again on rediscovery, the postponement clock, the save retry, Ollama on its own network, the notification-key test widened to the profiles.

### First run by the owner, 2026-12-08

With real models on a CPU (Apple Silicon, Docker VM with 31 GiB), Qwen3-ASR-0.6B and the forced aligner in float32: the transcription worker was killed for memory at the 8G default (`docker events`: `oom`, then `die 137`, on every job). With 16G it ran; the cgroup's `memory.peak` read 11.93 GiB and `docker stats` showed 8.6 GiB and about 4 CPUs during a job. The default is now 16G. Wall time per minute of audio and the AC-09 transcript check are still to record.

First speed figures, from the progress lines below (owner's runs, 2026-12-08, English, Qwen3-ASR-0.6B with the aligner, float32): in the container with 4 CPUs, 196 s of work for 215 s of audio over four chunks, about 0.9× real time for the whole 24-minute video; run natively on the same Mac's CPU (WI-023), 37.8 s for 269 s over five chunks, about 7.1×.

The worker's log said nothing between taking a job and finishing it, so a long transcription looked stuck. It now logs, with the job ID and the YouTube video ID on each line: `downloading audio`, `audio downloaded` (seconds), `audio split into chunks` (audio seconds, chunk count), `speech models ready` (seconds, including the first load), `chunk transcribed` for each chunk (n of N, its audio seconds and how long it took) and `transcript built` (segments, language); then the worker's `job succeeded`. The chunk lines also give the benchmark's real-time factor. No transcript text is logged (spec §17.8).

Before the first summary (2026-12-08): Ollama 0.40.21's `serve --help` says its context length defaults to "4k/32k/256k based on VRAM", so in the container, with no GPU, each model got 4096 tokens while the worker sized its prompts for `NT2W_SUMMARY_CONTEXT_TOKENS` (8192), and Ollama would have cut every long prompt without an error. The `ollama` service now gets `OLLAMA_CONTEXT_LENGTH` from that setting; `tests/integration/test_compose_summary_context.py` fails without it.

## Follow-ups

- **Run AC-09 and the first benchmark** (steps above); then pin Debian's `ffmpeg` version in `backend/Dockerfile` and confirm the Ollama index digest with the registry (`docs/dependency-baseline.md`).
- **Library (WI-018's follow-ups):** a distinct failed-summary state needs an API value and a frontend label; mapping it to `failed` would hide a transcript the user can read and search, so the page shows "summarising" until then. A user-facing reason for a failed video needs a stored, user-worded reason on the job (M6 slice 2 shows the internal one to administrators).
- **Confirmed for WI-018:** `process_video` succeeds only by storing a complete transcript (`store_first_transcript` in the completing transaction) or by finding one already complete (`_find_input`); there is no other successful path.
- **Explicit reprocessing** (FR-08, administrative) for videos past the three-failure bounds of `process_video` and `summarise_video`.
- **A follower who subscribes while a summary is being saved** may miss that video's delivery until a later check finds it again (reliability review, very rare): `enqueue_deliveries` could lock the video row first (WI-022's code).
- **Ollama as a non-root user** needs its model folder owned by that user (an init step or a pre-created volume); until then it runs as root without capabilities on its own network (ADR-0013). Ollama also tries to reach ollama.com at start.
- **Not yet tested:** a crash between commit and acknowledgement across a stage boundary, SIGTERM during a summary, and Redis restored empty with several stage streams (reliability review); the queue gate tests cover the single-stream cases.
- **Trimming acknowledged entries** (`XTRIM … ACKED`): M6 slice 5.
- **Fixed 2026-12-10: a video with no speech is done, not failed.** In the owner's stack a 65-second video with music only was transcribed into a complete transcript with no segments and no language (spec §19.6), and its summary job then failed for good ("no language to summarise in"), so the video showed as failed and was listed among Admin jobs' failed jobs. Now `pipeline.transcription_stage.queue_summary`, the one place a summary job is queued (after transcription, and on rediscovery), queues none for a video whose transcript has no segment (`videos.transcripts.has_speech`); a summary job that exists already for such a video succeeds with nothing stored and no deliveries; the library reports the state `no_speech`, and the video page says "No speech was found in this video, so it has no transcript or summary." in each tab. FR-11 says the same. **A fix decided under delegation, confirmed by the owner on 2026-12-10 (pull request #3).** The parameter `nothing-to-summarise` of `test_c3_a_summary_that_would_fail_again_fails_the_job_at_once` asserted the old failure and is replaced by `test_wi017_a_summary_job_for_a_video_with_no_speech_finishes_with_nothing_to_do`. An old failed summary job of such a video stays failed in the jobs table; nothing rewrites it.
