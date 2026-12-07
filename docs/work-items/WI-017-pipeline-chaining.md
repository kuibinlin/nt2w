# WI-017: A queued video becomes a transcript and then a summary, each stage once, through the queue, with live streams and model outages waiting instead of failing

- **Status:** In progress
- **Milestone:** M3 (slice 7, as far as it can go without real models or YouTube)
- **Requirements:** FR-07, FR-08, FR-09 (the worker), FR-11 (the summary job)
- **Spec sections:** §5, §7, §10 (`processing_jobs.video_id`), §13 (AC-07, AC-08, AC-09), §17.1, §17.3, §17.5, §18.3, §18.4, §19.9, §19.10
- **Depends on:** WI-008 (queue), WI-011 (download), WI-012 (summary stage), WI-013 (transcript storage), WI-014 (transcription worker) · decisions ADR-0005, ADR-0006, ADR-0008; ADR-0013 taken here under the owner's delegation; OD-01, OD-12 and OD-18 stay Open (no host, no model chosen, no CUDA image)

## Outcome

A `process_video` job, once queued, runs on a transcription worker that downloads, transcribes and stores the video's transcript, and in the same transaction queues the video's `summarise_video` job; a general worker then writes the summary with the configured local model and stores it with that job's success. Repeating either job for a video that already has its result costs no download, no model and no summary call (AC-07). A live stream, a YouTube bot check or a summary model that is not installed makes the job wait, without using up its attempts, instead of failing. An operator starts the transcription worker and, if wanted, Ollama behind Compose profiles; the default stack stays light.

## In scope

- A `pipeline` feature package that composes the stages, the one place that lists which work each job stage does:
  - the transcription job (moved from `asr/stage.py`, as ADR-0008 asked): finds the job's video, does nothing but queue the summary when its transcript is already complete, otherwise downloads and transcribes, and stores the transcript (only while none is complete) with the summary job;
  - the summary job: reads the completed transcript, finds a stored summary or writes one outside any transaction under the heartbeat, stores it with the job's success; the place notification deliveries (M5 slice 2) will be queued is named;
  - error classes: an alignment failure or a refused download fails at once; a live or upcoming stream and a bot check are postponed; `ChatModelNotReady` is postponed and logged as an error; `ChatModelFailed`, `SummaryImpossible` and a missing transcript fail at once; other errors are retried;
  - worker roles: `general` (no-op and summaries) and `transcription` (`process_video`), each stage on its own stream with its own concurrency (settings: one transcription and one summary at a time by default); start-up checks: the transcription worker refuses to start without the model revisions, the `asr/` packages or FFmpeg, naming each; the general worker without a summary model runs no summaries and says so; the transcription worker sweeps abandoned job folders.
- Small, general extensions of `n2watch.jobs`: a job names its video (`processing_jobs.video_id`, spec §10, as WI-015 adds it); a stream per stage, chosen by the dispatcher from the job's stage (§18.3); a worker runs a list of stages each with its own concurrency; `JobPostponed`, an outcome that waits without spending an attempt, bounded by the job's age.
- `videos.title` (spec §10, as WI-015 adds it) for the summary prompt; a reader of a video's processing state; storing a transcript only while none is complete (WI-013's follow-up).
- Containers: an `asr` target in `backend/Dockerfile` (the `asr/` environment and Debian's FFmpeg); a `transcription-worker` service behind the `asr` profile; an `ollama` service behind the `ollama` profile, pinned by digest; summary, download, transcription and concurrency settings passed to the job processes.
- ADR-0013 (stage chaining and streams, postponement, the operator's part); settings in `.env.example`.

## Out of scope

- Discovery queueing `process_video` (WI-015) and its one-job-per-video index; notification deliveries after the summary (M5 slice 2); the admin jobs page showing postponed and failed jobs (M6 slice 2); explicit reprocessing (FR-08, administrative).
- Running the real models or Ollama, downloading weights, pinning the model revisions, choosing the summary model (OD-12): not possible on this machine (no network). AC-09 and the first benchmark are therefore **not verified**; the steps an operator runs are below.
- Building the `asr` image (it installs PyTorch); a CUDA image (OD-18); the host (OD-01).
- Stream trimming (M6 slice 5); progress writes (M6 slice 2).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-07 | A repeated job for a video that already has its result does no expensive work: no download or model load for a complete transcript, no chat-model call for a stored summary | integration | `test_pipeline_end_to_end.py`: after the whole pipeline, a second `process_video` job completes without downloading or loading models and queues a summary job that completes without calling the model; one transcript, one summary |
| AC-08 | When the summary fails after transcription, only the summary is retried; the transcript stays as it was | integration | `test_summary_stage.py` and the end-to-end test: the chat model is unavailable once; the job waits to retry, the transcript is unchanged; the retry stores the summary without transcribing again |
| AC-09 | English and Mandarin sample videos give original-language, aligned transcripts | manual | **Not verified** (no models, no YouTube): steps under "Not verified" |
| C1 | The transcription job stores its transcript and queues the video's summary job (with its outbox event) in the transaction that completes it; a lost lease commits neither; a video whose transcript is complete is not downloaded, and its summary job is queued | integration | `test_transcription_stage.py` |
| C2 | The summary job writes the summary outside any transaction while the heartbeat keeps the lease, and stores it with its success; a lost lease stores nothing; a stored summary is reused without calling the model | integration | `test_summary_stage.py` |
| C3 | Errors by class: an alignment failure, a refused download, `ChatModelFailed`, `SummaryImpossible` and a missing transcript fail at once; a live or upcoming stream, a bot check and `ChatModelNotReady` postpone the job; other errors are retried | integration | `test_transcription_stage.py`, `test_summary_stage.py` |
| C4 | A postponed job waits without using an attempt, its message re-armed for when it is due; a job older than the limit fails instead; the postponement is fenced | integration | `test_job_lifecycle.py` |
| C5 | The dispatcher sends each job to its stage's stream; a worker reads only its stages' streams, each with its own number of jobs at once | integration | `test_streams.py` |
| C6 | Start-up: the transcription worker refuses to start without the model revisions, the `asr/` packages or FFmpeg, naming each; the general worker without a summary model runs no summaries and logs why | unit | `test_workers.py` |
| C7 | One video goes from a queued `process_video` job to a stored summary through the real dispatcher, Redis streams and both workers, with a fake YouTube, fake speech models and a fake chat model | integration | `test_pipeline_end_to_end.py` |
| C8 | `make up` and `make stack-test` build neither the `asr` image nor Ollama; the profiles' services are valid Compose | manual + stack test | `make stack-test`; `docker compose --profile asr --profile ollama config` |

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
7. Done check.

## Progress

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
