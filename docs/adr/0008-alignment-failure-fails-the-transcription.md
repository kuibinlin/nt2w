# ADR-0008: An alignment failure fails the transcription at once; no text-only transcript is kept

- **Status:** Accepted under delegation, 2026-12-08 — owner to confirm
- **Date:** 2026-12-08
- **Decided by:** owner (delegated to the agent's judgement in the WI-014 session)
- **Closes:** OD-14
- **Spec sections affected:** FR-09 (last bullet: "Final degraded-mode policy TBD"), §13 AC-23, §17.5, §19.5, §19.11

## Context

FR-09 asks that when timestamp alignment fails, the failure is recorded and either retried or shown as a clearly marked text-only result, and never turned into a misleading playback link. AC-23 accepts "visible failure or explicitly marked degraded result". Section 17.5 adds that alignment "retries separately where input text/audio remains available". Dongle fails the video and discards the recognised text (§19.11).

Alignment fails in three ways (§19.5, §19.6, WI-005): the aligner refuses the chunk's language (Japanese, say, or a language the recogniser did not name); the aligner returns tokens that do not match the recognised text; or it returns no tokens for text with speech. Each is decided by the audio, the recognised text and the model versions. Recognition decodes greedily, so for one video and one model revision every attempt gives the same text and fails the same way. Out-of-memory errors and other crashes are not alignment failures: they are transient and retried as any other error (ADR-0005).

No real English or mixed-language audio has been aligned yet (OD-17, M3 slice 7), so how often alignment fails is not known.

## Options considered

| Option | For | Against |
|---|---|---|
| Fail the job at once, no transcript (chosen) | No timestamp can be wrong, because none is saved. Proven in Dongle. Nothing new in the data model, the pages or search. A deterministic failure costs one recognition, not five. Visible to administrators through the job's status and `last_error` (AC-23 "visible failure") | The recognised text is lost; the video has no transcript and no summary until the cause is fixed and the job retried by an administrator (M6) |
| Retry under the normal bounded attempts, then fail | No new rule in the queue | Repeats recognition up to five times for a failure that recurs every time; against "no unnecessary repeated AI work" (§12) |
| Keep a text-only transcript marked degraded | The text can be read and summarised | Needs a status, a marked display, search without playback links, and a summary that may be built on unaligned text, across M3 to M5; the spec calls the policy TBD and a later choice can add it without undoing this one |
| Keep each chunk's text and retry alignment alone | Fixes transient aligner faults without repeating recognition | No transient alignment fault is known; a per-chunk text store is machinery for a need not seen yet |

## Decision

- Any alignment failure of a chunk (the aligner refuses the language or the text, the recogniser names no language for speech, speech gets no tokens, or the tokens do not match the text) fails the whole transcription with `AlignmentFailed`. Nothing of the transcript is saved: no segments, no text.
- The transcription stage reports it to the queue as a permanent failure: the job ends `failed` after this attempt, without retries, and `last_error` records the reason. The message gives positions and the model's language name, never transcript text (§17.8).
- Any other error during transcription stays transient and is retried under ADR-0005.

## Consequences

- A video whose alignment fails has no transcript and so no summary or search results, until an administrator retries it (M6 slice 2) after a fix, such as a new model revision or a corrected rule.
- The queue gains a general permanent-failure class (`PermanentJobError`), which the download stage's permanent refusals (WI-011) can use too.
- A degraded text-only result, or retrying alignment without recognition, can be added later by a new ADR without changing what is stored now.

## How we will know it was wrong

On real audio in M3 slice 7 or in operation, alignment fails for more than an occasional video, or fails for reasons that a second attempt fixes. Then keep the recognised text, retry alignment alone, or show a marked text-only transcript.
