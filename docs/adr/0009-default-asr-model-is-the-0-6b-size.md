# ADR-0009: Qwen3-ASR's size is a setting, 0.6B by default until the benchmark on the deployment host

- **Status:** Accepted under delegation, 2026-12-08 — owner to confirm
- **Date:** 2026-12-08
- **Decided by:** owner (delegated to the agent's judgement in the WI-014 session)
- **Closes:** OD-03, for the default only; the benchmark FR-09 asks for is still to be run (M3 slice 7, on the OD-01 host)
- **Spec sections affected:** FR-09, §16, §17.5, §19.10

## Context

FR-09 and §17.5 ask that Qwen3-ASR 0.6B and 1.7B be evaluated against the hardware; §16 says to benchmark on the actual deployment before committing to throughput. The host is not chosen (OD-01) and no CUDA image exists (OD-18), so the benchmark cannot be run yet. The transcription worker (WI-014) still needs a default. Dongle's measurements (§19.10, single observations on Mandarin, not benchmarks): 0.6B with the aligner on 6 CPU cores ran at about 1.7x real time and peaked at about 10 GB; 1.7B was slower and peaked at about 15 GB; on one test 0.6B's text matched 1.7B's 99.9%. No English figures exist.

## Options considered

| Option | For | Against |
|---|---|---|
| A setting, default 0.6B (chosen) | Fits more machines (about 5 GB less at peak on CPU) and runs faster; the only accuracy evidence shows little difference in Mandarin; changing size is one variable | May be less accurate in English or noisy audio, which is not measured |
| A setting, default 1.7B | Upstream's larger model; Dongle's MLX default | About 15 GB on CPU, slower; an unknown host may not hold it with Ollama beside it |
| No default: the operator must choose | Forces the decision onto measured evidence | The stack cannot run without reading a benchmark that does not exist yet |

## Decision

`N2WATCH_TRANSCRIPTION_MODEL` is `Qwen/Qwen3-ASR-0.6B` (default) or `Qwen/Qwen3-ASR-1.7B`, together with `N2WATCH_TRANSCRIPTION_MODEL_REVISION`, the commit of that model's `-hf` checkpoint. The aligner is `Qwen/Qwen3-ForcedAligner-0.6B`, the only one, with `N2WATCH_TRANSCRIPTION_ALIGNER_REVISION`. The worker refuses to load a model whose revision is not set: the revisions are looked up when the weights are first downloaded (M3 slice 7), never guessed. Each transcript records the model names with their revisions (§18.4, §19.11).

## Consequences

- A deployment that wants 1.7B sets one variable; transcripts made before keep their recorded model.
- The benchmark of both sizes in English and Mandarin remains a release task (M3 slice 7, M6), on the host OD-01 chooses.

## How we will know it was wrong

The M3 slice 7 evaluation shows 0.6B clearly worse than 1.7B in English or Mandarin on representative videos, or the chosen host has the memory and speed to run 1.7B within the throughput target.
