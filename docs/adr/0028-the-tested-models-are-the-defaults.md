# ADR-0028: The models NT2W was tested with are the defaults: the Qwen3 revisions and qwen3:4b-instruct

- **Status:** Accepted, 2026-12-11
- **Date:** 2026-12-11
- **Decided by:** owner ("yes do it, and the summary model default too", 2026-12-11)
- **Closes:** none. Amends ADR-0006 (the summary model had no default), ADR-0008 (the transcription worker refused to start without both revisions) and ADR-0027 (the default summary model was named in the documents only)
- **Spec sections affected:** §16, §18.4

## Context

A new installation transcribed nothing until its operator found two 40-character commits on Hugging Face, and summarised nothing until they uncommented the summary model in `.env`. On the owner's second machine (2026-12-11) both steps went wrong in turn: no log, then a revision the settings refused. Someone who clones the public repository would meet the same. The reason for having no defaults has gone: the owner's Mac has run these models since WI-023 (the benchmark of WI-034, the phone check of WI-032), and the database there records that all 11 of its transcripts were made with `Qwen/Qwen3-ASR-0.6B@7f1569a48a89f3e3f4dc3a5c9d28bddd903bc76c` and `Qwen/Qwen3-ForcedAligner-0.6B@c07281df297b9905d24a508279258cccf987a064`, the only versions in its model cache. Spec §18 still requires pinned revisions; a default commit is a pin.

## Options considered

| Option | For | Against |
|---|---|---|
| A. The tested revisions and model are the settings' defaults; `.env` may set others (chosen) | A clone runs end to end with no model setting; every installation runs the tested versions; still pinned | A model change is a code change, tested first; an operator who wants no summaries must say so |
| B. Keep them in the documents only (ADR-0008, ADR-0027 as they stand) | Nothing runs that the operator did not choose | The failures above, for every new operator |
| C. Default to the newest commit at start-up | Always current | Not pinned (spec §18); transcripts would change without a test |

## Decision

- `NT2W_TRANSCRIPTION_MODEL_REVISION` defaults to the tested commit of the model chosen in `NT2W_TRANSCRIPTION_MODEL`: `7f1569a48a89f3e3f4dc3a5c9d28bddd903bc76c` for Qwen3-ASR-0.6B. Qwen3-ASR-1.7B has no tested commit, so with it the worker still refuses to start until one is set, and says why. `NT2W_TRANSCRIPTION_ALIGNER_REVISION` defaults to `c07281df297b9905d24a508279258cccf987a064`. The commits live in `backend/src/nt2w/core/settings.py` (`TESTED_MODEL_REVISIONS`, `TESTED_ALIGNER_REVISION`).
- `NT2W_SUMMARY_MODEL` defaults to `qwen3:4b-instruct` (`DEFAULT_SUMMARY_MODEL`). Set empty, it switches summaries off: their jobs wait, attempts untouched (ADR-0013). The load test does this.
- ADR-0013's handling of the summary server is unchanged. A server that lacks the model (Ollama before the model is pulled) postpones summary jobs; a server that cannot be reached is retried, and its summaries fail for good once their attempts are spent, which raises the repeated-failures alert. Making an unreachable server postpone too was tried and withdrawn on review: no alert would come for up to `NT2W_JOB_POSTPONE_MAX_HOURS`, and a restart of a few seconds would delay every due summary by up to `NT2W_JOB_POSTPONE_MINUTES`.
- The scripts that start a process natively from `.env` read it as Docker Compose does (surrounding quotes, spaces and a trailing comment are not part of a value), and `make up` says when no transcription worker is chosen.

## Consequences

- A fresh clone needs only the choice of where the models run (section 2 of `.env.example`) to transcribe and summarise.
- Moving to newer model versions is a deliberate change: test them, then change the constants, `docs/dependency-baseline.md` and the version manifest together. Existing transcripts keep the revisions they were made with (`videos.asr_model`, `aligner_model`).
- A value set in `.env` still wins. An installation whose `.env` names these same commits sees no change.
- On upgrade, an installation whose `.env` left `NT2W_SUMMARY_MODEL` unset so that summaries would not run now runs them, and without a reachable server they fail for good. Such an installation sets `NT2W_SUMMARY_MODEL=` before upgrading (setup guide, section 10).
- The summary model's licence (Apache-2.0, ADR-0027) now applies by default; the setup guide still tells an operator who changes it to read the new model's licence.
- The 1.7B model's commit and other summary models are for an operator to test and set, as before.

## How we will know it was wrong

A tested revision disappears from Hugging Face, or a better model is measured on the deployment host: change the defaults through `/dependency`. If operators routinely want transcripts without summaries, the empty-model switch should become a named setting.
