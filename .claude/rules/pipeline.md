---
paths:
  - "asr-env/**"
  - "backend/**/pipeline/**"
  - "backend/**/transcri*/**"
  - "backend/**/asr/**"
---

# Speech pipeline: download, recognition, alignment, segments

Spec: FR-09, FR-10, sections 17.5 and 19. Section 19 records what worked in the Dongle project; ask the `dongle-researcher` agent how Dongle handled a case before working one out afresh.

- **Three things carry the name; one holds the code.** `asr-env/` is the transcription worker's environment (a manifest, a lockfile, a Python version) and takes no code. The package `nt2w.asr` runs the models; `nt2w.transcription` holds the pure text-and-time rules. The Compose profile `asr` and the Dockerfile stages `asr-build` and `asr` keep their names, because a `.env` chooses the profile by it (ADR-0003, amendment of 2026-12-12).
- **Pure pipeline.** Decoding, chunking, alignment and segment building contain no web, database or queue code, and are tested with fake models and synthetic audio. Unit tests never download a model or contact YouTube.
- **Never invent a timestamp.** Segment times come from aligned tokens. The one permitted interpolation is inside a single aligned token that spans a symbol, bounded by that token's start and end (spec §19.6).
- **Fail closed.** If the tokens and the text do not match, raise an alignment error and save nothing. Wrong timings are worse than no timings.
- **One recognition run per video.** The readable transcript is derived from the stored segments, never from a second run or an LLM rewrite (FR-10).
- **Chunks do not overlap** and cover the audio exactly; each timestamp is clamped to its chunk, then shifted by the chunk's offset (spec §19.3).
- **Units.** Models speak seconds; storage is integer milliseconds, converted once at the boundary. After conversion: start ≥ 0, end ≥ start, segment starts never decrease.
- **Language.** English and Mandarin, detected per chunk. Dongle's rules are Chinese-only; the English and mixed-language rules of spec §19.7 are required and are not yet proven, so they need tests on real audio.
- **Record what happened.** Model names and revisions, the truncated flag, and any degraded result are stored with the transcript and visible to administrators.
- **Heavy imports are lazy.** Only the transcription worker loads PyTorch, MLX or the models, and only when its first job needs them.
- **Audio is temporary.** One folder per job, named after the job ID, removed when the job ends whether it succeeded or failed.
- **Only video IDs reach yt-dlp**, as a canonical watch URL built from the validated ID. Do not work around YouTube access controls.
