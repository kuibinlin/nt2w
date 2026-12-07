# WI-014: A video's audio is downloaded and becomes a timed transcript in one job under its lease, with the models loaded once, the lease kept during inference and a stopped worker costing no attempt

- **Status:** In progress
- **Milestone:** M3 (slice 4)
- **Requirements:** FR-07, FR-08, FR-09
- **Spec sections:** §5, §6, §12 (Maintainability: one seam per speech backend), §13, §16, §17.3, §17.5, §18.2, §18.4, §19.3 to §19.6, §19.9 to §19.13
- **Depends on:** WI-005, WI-007 (pure pipeline), WI-008 (queue), WI-013 (transcript storage, its `Transcript` type) · decisions OD-02 (ADR-0001), OD-17 (Confirmed); OD-14 and the OD-03 default decided here under the owner's delegation, OD-35 by the coordinating session (all in ADR-0008); OD-01 and OD-18 stay Open (no host chosen, no CUDA image)

## Outcome

The transcription stage exists and can be run by a worker: in a `process_video` job it downloads the video's audio into the job's own folder (WI-011's `downloaded_audio`, OD-35), decodes it with FFmpeg, recognises and aligns it chunk by chunk through a speech-model seam, and saves the video's segments, language, truncation mark and model names in the transaction that completes the job, only while the lease is still the worker's. The models load once per process. The lease is kept while inference blocks. A lost lease or SIGTERM stops the inference at the next chunk; SIGTERM returns the job to the queue without using up an attempt. An alignment failure saves no timings and fails the job at once, visibly.

## In scope

- A feature package `n2watch.asr` (ADR-0003 as amended by WI-013: code that touches a model or the queue is a feature, not part of the pure `transcription` package):
  - **the seam** `SpeechModels` (spec §12 "speech backend"; Dongle's name): `recognise(samples)` (the language is always detected) and `align(samples, text, language)`, with Dongle's fake in the tests;
  - **decoding** with FFmpeg to 16 kHz mono float32, no shell, local files only, with a timeout (§19.3);
  - **the chunk loop** `transcribe`: empty audio loads no model; chunks of the configured length; silent chunks are not aligned; aligned seconds become integer milliseconds inside their chunk; the token budget and the truncation mark; per-chunk language; segments built by the pure pipeline; a stop check before each chunk;
  - **the transformers adapter** (ADR-0001), imported lazily, loaded once per process under a lock, with the `-hf` checkpoint names, a pinned revision, device and dtype choice; and the parts of it that need no model (checkpoint names, device, dtype, token budget, truncation test) unit-tested;
  - **the stage's job work**: finds its video, downloads and transcribes in a thread while the heartbeat keeps the lease, one transcription per process at a time, sets the stop flag when cancelled, maps a refused download and an alignment failure to a permanent failure, and returns what to save.
- Small, general extensions of `n2watch.jobs` (ADR-0005 deferred them to this slice):
  - work may return a function that saves its result; it runs in the transaction that completes the job, after the fencing check;
  - a failure that would recur on every attempt (`PermanentJobError`) fails the job at once;
  - SIGTERM releases a running job: back to `queued`, the attempt not counted, its outbox event re-armed at once (AC-31);
  - the worker's concurrency limit holds across receiver restarts, and shutdown waits for every job the process runs, not only the current receiver's.
- `JobStage.PROCESS_VIDEO` (the kind the discovery slice enqueues), settings (model size, revisions, device, chunk length, maximum segment length, decode timeout) in `.env.example`.
- The `asr/` environment of spec §18.2: `pyproject.toml` with exact pins checked on PyPI, the backend as a path dependency, PyTorch's CPU index on Linux. Not installed.
- ADR-0008 (OD-14, alignment failure; OD-03, default model size; OD-35, download inside the job) and the matching specification edits.

## Out of scope

- Chaining storage and the summary after the transcription, finding the job's video (the job's video reference is added with discovery, WI-015), and the transcription worker's process entry and Compose service: M3 slice 7. The video lookup and the saving are passed in; this item proves them with test doubles and with WI-013's `store_transcript`, and the download with WI-011's `downloaded_audio` over a fake YouTube.
- A video that will be available later (a live stream) waiting without spending attempts: the queue has no such outcome yet; such a download failure is retried like a transient one (M3 slice 7).
- Removing the audio when the job ends: `downloaded_audio` (WI-011) removes the attempt's folder however its block ends; this item runs the transcription inside the block. After SIGTERM the block ends when the inference thread reaches its next stop check.
- Running the real models: no weights are downloaded and no ML package is installed (owner's constraint for this slice). The adapter is written and its pure parts are tested; recognition and alignment on real audio are M3 slice 7 (AC-09, AC-10 on real audio, benchmark).
- A CUDA image (OD-18) and the host (OD-01); the transcription image itself.
- A text-only degraded transcript (rejected in ADR-0008); progress reporting (no progress column; admin jobs page, M6 slice 2); MLX (not in the spec's stack).
- Showing truncated transcripts and failed jobs to administrators: the flag is stored by WI-013's columns; the admin pages are M6 slice 2.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-10 | Long audio in chunks: every timestamp is on the original timeline, inside its chunk, and nothing is recognised twice | unit | `test_transcribe.py`: three chunks of fake speech; each chunk recognised once; tokens shifted by the chunk's start in ms and clamped inside it; segments ordered |
| AC-23 | Alignment unavailable: no timestamp is made up; the failure is visible | unit + integration | `test_transcribe.py`: aligner refusal, speech without tokens, tokens that do not match, no language reported each raise `AlignmentFailed` with no segments; `test_transcription_stage.py`: such a job ends `failed` after one attempt with the reason in `last_error`, and nothing is saved |
| AC-29 | The model stops at its token limit in one chunk: the transcript is marked truncated | unit | `test_transcribe.py`: one truncated chunk of three marks the transcript; `test_transformers_models.py`: the truncation test on token IDs (budget reached and no end token) |
| AC-30 (part) | Recording the alignment error | integration | As AC-23: `last_error` holds the position-only message |
| AC-31 (part) | SIGTERM during a job: the job returns to the queue without using an attempt, and another worker completes it | integration | `test_worker_stop.py`: a child-process worker blocked in a thread gets SIGTERM; it exits; the job is `queued`, attempts 0, its outbox event re-armed; a second worker finishes it with attempts 1 |
| Gate: long-running lease renewal (§17.8, §18.3) | The lease is extended while inference blocks a thread | integration | `test_transcription_stage.py`: fake models that block in `recognise` for several heartbeats; the lease expiry moves forward meanwhile |
| C1 | Models load on the first job that needs them and are kept; two threads asking at once load once; empty audio loads none | unit | `test_transcribe.py`, `test_speech_models_cache.py` |
| C2 | A lost lease or a cancelled job stops the inference at the next chunk, and nothing is saved | unit + integration | `test_transcribe.py`: the stop check before each chunk; `test_transcription_stage.py`: the lease is taken by another worker during chunk 1; chunk 2 is never recognised; nothing saved |
| C3 | The stage's result is saved in the transaction that completes the job, and only while the lease holds; a job whose input says there is nothing to do completes without loading models | integration | `test_transcription_stage.py`: with `store_transcript`, the segments and the job's success appear together; a stale lease saves nothing; `None` input completes with no model load |
| C4 | One transcription at a time per process, and the job concurrency limit holds across receiver restarts; shutdown waits for jobs started by an earlier receiver | unit + integration | `test_transcription_stage.py` (two jobs, one model at a time); `test_worker.py` (slots shared by registrations, wait until idle) |
| C5 | A failure that would recur fails the job at once; the release after SIGTERM is fenced | integration | `test_job_lifecycle.py`: `PermanentJobError` → `failed` after one attempt; a stale lease cannot release |
| C6 | Decoding: any audio file becomes 16 kHz mono float32; an unreadable file, a missing FFmpeg and a timeout raise a transcription error naming no more than FFmpeg's last line | unit | `test_audio.py` (real FFmpeg where present, else skipped) |
| C7 | Settings: model size is one of the two Qwen3-ASR sizes, revisions are 40-hex commit IDs, chunk and segment lengths are bounded; the adapter refuses to load without a pinned revision, naming the variable | unit | `test_transcription_settings.py`, `test_transformers_models.py` |
| C8 | Nothing heavy is imported until the first job: importing the stage loads no torch, transformers or numpy; with torch missing, loading raises a transcription error | unit | `test_transformers_models.py` |

Failure cases to test: crash or interruption (SIGTERM, lease lost mid-inference) · duplicate (input already transcribed: no-op) · bad input (unreadable audio, mismatched tokens, unsupported language) · bad configuration (C7).

## Approach

- **The seam is at the model calls, not around the whole transcription.** `SpeechModels` has the two calls Dongle's fake already stands in for; everything between them (chunking, budget, silent chunks, offsets, truncation, language, segments, the stop check) is N2Watch code tested with the fake. The transformers adapter is as thin as Dongle's.
- **Inference in a thread, heartbeat on the event loop** (spec §19.9 adaptation). The work awaits `asyncio.to_thread`; the heartbeat task of WI-008 keeps beating. When the work is cancelled (lease lost, SIGTERM) a `threading.Event` is set, and the loop checks it before each chunk; a running chunk finishes first, since a native call cannot be interrupted. A process-wide lock lets one transcription use the models at a time, so a stopped job's last chunk never overlaps the next job's first.
- **SIGTERM releases, it does not finish** (§19.9). `run_job` watches the process's stop event; when it is set during work, the work is cancelled and `release_job` puts the job back to `queued` with the attempt uncounted and its outbox event due now, fenced like every other write. Dongle did the same with a `KeyboardInterrupt` on the main thread; in an async worker the stop event takes that role.
- **Results commit with the job.** Work returns a save function; `run_job` locks the job (fencing check) and then saves, in one transaction, so WI-013's rule "job row before video row" holds. If saving raises, the attempt fails like any other.
- **Alignment failure fails closed and is permanent** (ADR-0008): no text-only transcript; recognition and alignment are deterministic, so a retry would repeat the work and fail the same way.
- **Integer milliseconds at the model boundary.** The adapter returns the aligner's seconds; `AudioChunk.timestamp_ms` (WI-005) converts once, clamped to the chunk.
- **No numpy in the backend** (as WI-005): decoding returns `array("f")`; the adapter wraps a chunk with `numpy.frombuffer` in the `asr/` environment.

Ported from Dongle at commit `677bf600c384a80807bd0f58f6280b08ff56d186`: `pipeline/transcribers/qwen_torch.py` (loading, recognition, alignment, chunk loop, token budget, truncation, device and dtype), `pipeline/transcribers/audio.py` (decoding), `worker/runner.py` and `db/job_queue.py` (release without counting the attempt), with their tests (`tests/unit/pipeline/test_qwen_torch.py`, `test_transcriber_audio.py`, `tests/unit/worker/test_runner.py`). Intended differences:

- Language is detected per chunk (no forced Chinese); the aligner gets the chunk's detected language; a chunk with speech but no language is an alignment failure rather than "Chinese".
- Chunk texts are joined with WI-007's rule, not with nothing; the video's language is the one heard longest (WI-007), not the first chunk's.
- Integer milliseconds; a chunk with speech and no tokens fails at once (Dongle checked only the whole transcript).
- A lost lease stops the inference at the next chunk, and the save is fenced (Dongle kept inferring and saved without a lease check).
- The model revision is pinned and recorded with the name; the truncation flag is stored (§19.11).
- FFmpeg reads local files only and has a timeout; its error carries the last line of its message but not the path.
- Default model 0.6B (ADR-0008), where Dongle's settings said 1.7B and its Compose file 0.6B.

## Steps

1. Work item, ADRs for OD-14 and OD-03, roadmap.
2. Jobs extensions: failing tests (permanent failure, release, save with completion, SIGTERM in a child process, slots), then the code.
3. `asr`: failing tests for decoding, the chunk loop and the adapter's pure parts; then the code; settings.
4. The stage work with real PostgreSQL: heartbeat during blocking inference, lost lease, save with `store_transcript`, permanent alignment failure.
5. `asr/pyproject.toml`; dependency baseline.
6. Done check: reviews (change, reliability, security), traceability, evidence.

## Progress

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
