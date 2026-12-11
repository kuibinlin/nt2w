# ADR-0008: The transcription job downloads its own audio; an alignment failure fails it at once, with no text-only transcript; Qwen3-ASR's size is a setting, 0.6B by default

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11; amended by ADR-0028, which gives the 0.6B model and the aligner their tested revisions as defaults
- **Date:** 2026-12-08
- **Decided by:** owner (delegated to the agent's judgement in the WI-014 session)
- **Closes:** OD-14; OD-35 (decided by the coordinating session under the owner's delegation); OD-03 for the default only (the benchmark FR-09 asks for is still to run, M3 slice 7, on the OD-01 host)
- **Spec sections affected:** FR-07, FR-09, §13 AC-23, §16, §17.3, §17.5, §18.3, §19.5, §19.9, §19.10, §19.11

Three decisions the transcription worker (WI-014) needs, recorded together: part 1 the alignment failure, part 2 the model size, part 3 where the download runs.

## Part 1: alignment failure (OD-14)

### Context

FR-09 asks that when timestamp alignment fails, the failure is recorded and either retried or shown as a clearly marked text-only result, and never turned into a misleading playback link. AC-23 accepts "visible failure or explicitly marked degraded result". Section 17.5 adds that alignment "retries separately where input text/audio remains available". Dongle fails the video and discards the recognised text (§19.11).

Alignment fails in three ways (§19.5, §19.6, WI-005): the aligner refuses the chunk's language (Japanese, say, or a language the recogniser did not name); the aligner returns tokens that do not match the recognised text; or it returns no tokens for text with speech. Each is decided by the audio, the recognised text and the model versions. Recognition decodes greedily, so for one video and one model revision every attempt gives the same text and fails the same way. Out-of-memory errors and other crashes are not alignment failures: they are transient and retried as any other error (ADR-0005).

No real English or mixed-language audio has been aligned yet (OD-17, M3 slice 7), so how often alignment fails is not known.

### Options considered

| Option | For | Against |
|---|---|---|
| Fail the job at once, no transcript (chosen) | No timestamp can be wrong, because none is saved. Proven in Dongle. Nothing new in the data model, the pages or search. A deterministic failure costs one recognition, not five. Visible to administrators through the job's status and `last_error` (AC-23 "visible failure") | The recognised text is lost; the video has no transcript and no summary until the cause is fixed and the job retried by an administrator (M6) |
| Retry under the normal bounded attempts, then fail | No new rule in the queue | Repeats recognition up to five times for a failure that recurs every time; against "no unnecessary repeated AI work" (§12) |
| Keep a text-only transcript marked degraded | The text can be read and summarised | Needs a status, a marked display, search without playback links, and a summary that may be built on unaligned text, across M3 to M5; the spec calls the policy TBD and a later choice can add it without undoing this one |
| Keep each chunk's text and retry alignment alone | Fixes transient aligner faults without repeating recognition | No transient alignment fault is known; a per-chunk text store is machinery for a need not seen yet |

### Decision

- Any alignment failure of a chunk (the aligner refuses the language or the text, the recogniser names no language for speech, speech gets no tokens, or the tokens do not match the text) fails the whole transcription with `AlignmentFailed`. Nothing of the transcript is saved: no segments, no text.
- The transcription stage reports it to the queue as a permanent failure: the job ends `failed` after this attempt, without retries, and `last_error` records the reason. The message gives positions and the model's language name, never transcript text (§17.8).
- Any other error during transcription stays transient and is retried under ADR-0005.

### Consequences

- A video whose alignment fails has no transcript and so no summary or search results, until an administrator retries it (M6 slice 2) after a fix, such as a new model revision or a corrected rule.
- The queue gains a general permanent-failure class (`PermanentJobError`), which the download stage's permanent refusals (WI-011) can use too.
- A degraded text-only result, or retrying alignment without recognition, can be added later by a new ADR without changing what is stored now.

### How we will know it was wrong

On real audio in M3 slice 7 or in operation, alignment fails for more than an occasional video, or fails for reasons that a second attempt fixes. Then keep the recognised text, retry alignment alone, or show a marked text-only transcript.

## Part 2: the size of Qwen3-ASR (OD-03, default only)

### Context

FR-09 and §17.5 ask that Qwen3-ASR 0.6B and 1.7B be evaluated against the hardware; §16 says to benchmark on the actual deployment before committing to throughput. The host is not chosen (OD-01) and no CUDA image exists (OD-18), so the benchmark cannot be run yet. The transcription worker (WI-014) still needs a default. Dongle's measurements (§19.10, single observations on Mandarin, not benchmarks): 0.6B with the aligner on 6 CPU cores ran at about 1.7x real time and peaked at about 10 GB; 1.7B was slower and peaked at about 15 GB; on one test 0.6B's text matched 1.7B's 99.9%. No English figures exist.

### Options considered

| Option | For | Against |
|---|---|---|
| A setting, default 0.6B (chosen) | Fits more machines (about 5 GB less at peak on CPU) and runs faster; the only accuracy evidence shows little difference in Mandarin; changing size is one variable | May be less accurate in English or noisy audio, which is not measured |
| A setting, default 1.7B | Upstream's larger model; Dongle's MLX default | About 15 GB on CPU, slower; an unknown host may not hold it with Ollama beside it |
| No default: the operator must choose | Forces the decision onto measured evidence | The stack cannot run without reading a benchmark that does not exist yet |

### Decision

`NT2W_TRANSCRIPTION_MODEL` is `Qwen/Qwen3-ASR-0.6B` (default) or `Qwen/Qwen3-ASR-1.7B`, together with `NT2W_TRANSCRIPTION_MODEL_REVISION`, the commit of that model's `-hf` checkpoint. The aligner is `Qwen/Qwen3-ForcedAligner-0.6B`, the only one, with `NT2W_TRANSCRIPTION_ALIGNER_REVISION`. The worker refuses to load a model whose revision is not set: the revisions are looked up when the weights are first downloaded (M3 slice 7), never guessed. Each transcript records the model names with their revisions (§18.4, §19.11).

### Consequences

- A deployment that wants 1.7B sets one variable; transcripts made before keep their recorded model.
- The benchmark of both sizes in English and Mandarin remains a release task (M3 slice 7, M6), on the host OD-01 chooses.

### How we will know it was wrong

The M3 slice 7 evaluation shows 0.6B clearly worse than 1.7B in English or Mandarin on representative videos, or the chosen host has the memory and speed to run 1.7B within the throughput target.

## Part 3: the download runs inside the transcription job (OD-35)

### Context

Sections 17.3 and 18.3 list a separate download queue and worker. FR-07 and §19.9 give each job its own folder, removed when the job ends, and §19.10 passes no audio between containers. A download job's audio would therefore be gone before a transcription job could read it. WI-011 built the download stage as a block (`downloaded_audio`) inside which the caller uses the audio, as Dongle's transcribe handler does.

### Options considered

| Option | For | Against |
|---|---|---|
| One job, `process_video`, downloads and transcribes in one worker process (chosen) | No audio crosses jobs or containers; the folder lives exactly as long as the job; a failed or stopped attempt leaves nothing behind; proven shape in Dongle | A download waits for the transcription worker's capacity; a retried transcription downloads again |
| A download job, then a transcription job, sharing a volume | Downloads scale apart from the GPU; a transcription retry reuses the audio | Audio outlives its job, needs its own retention and clean-up, and a shared volume between containers (§17.1) |

### Decision

The job that transcribes a video, stage `process_video`, also downloads its audio, inside the same attempt and worker process. Its message carries the job ID; the job identifies the video (`videos.id`), whose YouTube ID the worker reads from the `videos` table. A refused download (private, members only, too long and the like) fails the job at once; a transient one is retried. The summary is chained after it (M3 slice 7). Decided by the coordinating session under the owner's delegation, 2026-12-08; confirmed by the owner on 2026-12-11.

### Consequences

- No separate download queue or worker container; §17.3's stream per stage becomes one stream for `process_video`, then summary and notification streams.
- A video that will be available later (a live stream) should wait without spending attempts; the queue has no such outcome yet (M3 slice 7).
- The transcription stage (`asr/stage.py`) composes other features: it calls `download.stage.downloaded_audio`, the queue's `jobs.service` and `jobs.worker`, and `videos.transcripts`, none of which is a `service.py`. The import contract lists these as named exceptions rather than widening the rule of ADR-0003; when M3 slice 7 builds the pipeline that chains stages, these imports should move there or behind each feature's `service.py`.
- Only one transcription uses the models at a time, so the worker that runs `process_video` must take one job at a time (a typed setting, default 1), not the queue's shared limit of ten: otherwise ten downloads run at once and nine jobs hold their decoded audio while they wait (spec §18.3). Wiring the worker is M3 slice 7.

### How we will know it was wrong

Downloads, not inference, hold the transcription worker most of the time, or retried transcriptions spend noticeable time downloading the same audio again.
