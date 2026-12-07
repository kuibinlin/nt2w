# ADR-0001: Load Qwen3-ASR through transformers' native support

- **Status:** Accepted
- **Date:** 2026-12-07
- **Decided by:** owner
- **Closes:** OD-02
- **Spec sections affected:** §16, §18.1, §18.4, §19.10

## Context

The specification named two ways to load Qwen3-ASR and the forced aligner and left the choice to the owner. It shapes the transcription environment, its dependency pins, and how much of Dongle's proven code can be brought across unchanged. The walking skeleton needs the answer to lay out the repository.

The evidence is Dongle, the owner's earlier project (spec section 19): it runs the transformers-native route on CPU and on Apple Silicon, for Mandarin. Nothing in either project has run on a CUDA GPU, and the `qwen-asr` package has not been run by the owner at all.

## Options considered

| Option | For | Against |
|---|---|---|
| Transformers-native loading of the `-hf` checkpoints | Proven in Dongle, with tests. Chunking, alignment and worker code port directly (spec §19.12). No dependency on a package at version 0.0.6 | CUDA build unproven. Versions must be re-verified for N2Watch |
| The `qwen-asr` package on Python 3.12 | Upstream's own tested combination | Pins an older transformers and Python. Not exercised by the owner. Dongle's code would need adapting to a different interface |
| Decide in milestone 3 | Decides with measurements from the target hardware | Leaves the repository layout and the dependency baseline uncertain through milestones 1 and 2 |

## Decision

The transcription worker loads Qwen3-ASR and Qwen3-ForcedAligner through Hugging Face transformers' native support, as Dongle does. The `qwen-asr` package is not used.

The transcription code keeps its own `asr/` environment with its own lockfile, as spec section 18.2 lays out, so this choice stays contained and can be reversed.

## Consequences

- Dongle's download, chunking, recognition, alignment and worker code and their tests are ported with `/port-from-dongle`, not rewritten.
- `qwen-asr` leaves the dependency baseline. The versions Dongle runs (spec §19.10) are the starting evidence, not N2Watch's pins: every version goes through `/dependency`.
- A CUDA build still has to be made and measured (OD-18), and English and mixed-language segment rules validated (OD-17), in milestone 3.
- Whether `asr/` could later share the backend's Python version and lockfile is not decided here.

## How we will know it was wrong

GPU wheels for the chosen versions do not exist for the deployment host (OD-01); the CUDA build's output differs from the CPU build's on the alignment fixtures; or upstream drops native support for these checkpoints.
