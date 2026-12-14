# ADR-0026: An NVIDIA build of the transcription image, chosen by a Compose file

- **Status:** Accepted
- **Date:** 2026-12-11
- **Decided by:** owner (that NT2W offers a CUDA build for hosts with an NVIDIA GPU); how it is built, under the owner's delegation
- **Closes:** OD-18
- **Spec sections affected:** §16, §17.1, §19.10, §19.11

## Context

NT2W will be published, and an operator may run it on a Linux server with an NVIDIA GPU. The transcription image carries PyTorch's CPU build, taken on Linux from PyTorch's CPU-only index so that the image does not hold several GB of CUDA libraries (spec §19.10), and it cannot use a GPU. The code already does: `NT2W_TRANSCRIPTION_DEVICE=auto` chooses `cuda` when PyTorch finds one, and loads the models in bfloat16 there (`backend/src/nt2w/asr/transformers_models.py`). Ollama's image finds an NVIDIA GPU by itself when the container is given one. The host chosen for now is the owner's Mac (ADR-0025), so no NVIDIA GPU is available to test on.

PyTorch 2.15.0 publishes CUDA builds for CPython 3.15 on Linux, for x86_64 and aarch64, on its cu132 and cu134 indexes only (checked 2026-12-11). PyPI's own Linux wheel of 2.15.0 depends on CUDA 13.2 libraries.

## Options considered

| Option | For | Against |
|---|---|---|
| A. Two dependency groups in `asr/pyproject.toml`, `cpu` (the default) and `cuda`, which uv will not install together; one lockfile holds both; a build argument chooses the group, and `compose.nvidia.yaml` sets it and gives the GPU to the containers | One lockfile, so both builds are pinned, and `make scan` reads both (Trivy lists the `cuda` group's packages, checked 2026-12-11); every existing `uv sync` and `uv run`, the Mac's native worker included, still gets the CPU build; an operator chooses with `COMPOSE_FILE`, as for the native workers | The lockfile holds 17 more packages, which only the CUDA build installs |
| B. A second project, `asr-cuda/`, with its own lockfile | The CPU lockfile does not change | Two copies of the same pins to keep in step |
| C. PyPI's default Linux wheel for every Linux build | Simplest | Every CPU image grows by several GB of libraries it cannot use (§19.10) |
| D. Leave it to the operator | No work | An operator with a GPU would have to edit the Dockerfile and the lockfile |

The CUDA version: cu132 rather than cu134, because it is the version PyPI's own 2.15.0 wheel is built against, and so the one most drivers will already carry.

## Decision

The `asr/` project puts PyTorch 2.15.0 in two conflicting dependency groups: `cpu`, the default, from the CPU-only index on Linux, and `cuda`, from PyTorch's cu132 index. The Dockerfile's `TORCH_BUILD` build argument (`cpu` by default) chooses the group. `compose.nvidia.yaml`, named in `COMPOSE_FILE`, builds the transcription image with `TORCH_BUILD=cuda` as `nt2w-transcription-cuda:local` and reserves the host's NVIDIA GPUs for the transcription worker and for Ollama.

## Consequences

- An operator with an NVIDIA GPU and the NVIDIA Container Toolkit adds the file to `COMPOSE_FILE` and runs `make up`; nothing else changes. The setup guide says how.
- The CUDA image is several GB larger than the CPU one. It holds NVIDIA's CUDA libraries, which PyTorch installs from PyPI under NVIDIA's own licence. NT2W publishes no images; the operator's build downloads them (licence review).
- The NVIDIA driver must support CUDA 13.2. With an older driver PyTorch finds no GPU: under `auto` the worker runs on the CPU; under `cuda` each transcription fails, and is retried, from the first job on (the models, and so the device, are loaded then, not at start-up).
- It has not run on a GPU. On the owner's Mac (arm64) the build ran every step that installs the environment, and PyTorch installed the same way in the same base reports a CUDA 13.2 build; the finished image was not produced there, for lack of disk (WI-035). Speed, memory and the bfloat16 branch are unmeasured (spec §19.11). The first operator with a GPU should run the benchmark (`docs/operations/benchmark.md`) and re-measure the 60-second chunk limit (§19.10).
- The two models sharing one GPU are not limited against each other; each runs one job at a time by default (§17.3).

## How we will know it was wrong

A run on an NVIDIA GPU fails to load the models, is slower than the CPU build, or runs out of GPU memory with the default settings; or PyTorch stops publishing the CUDA 13.2 build for the pinned version.

## First run on a GPU, 2026-12-13 and 14

The build ran on the owner's home server: Ubuntu 24.04, an NVIDIA GeForce RTX 3060 (12 GB), driver 620.73.04, NVIDIA Container Toolkit 1.20.2-1, with `compose.nvidia.yaml` as the setup guide says and nothing else changed. It built, loaded both speech models on the GPU at their first job, and transcribed seven English videos of 12 to 62 minutes, with the download, at 14.5× to 19.7× real time, each at its first attempt; the transcription worker held 4.8 GB of the GPU's 12 GB. The owner checked the hour-long video's timestamps on YouTube: they landed on the words. Figures: `docs/operations/benchmark.md`, "A second machine". None of the conditions under "How we will know it was wrong" was met, so the decision stands.

Still unmeasured on a GPU: two transcription jobs at once, Ollama's place on the GPU, the bfloat16 branch read from the worker's log rather than from the code, and the 60-second chunk limit (§19.10).
