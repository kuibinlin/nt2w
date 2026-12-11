# WI-035: An operator with an NVIDIA GPU runs transcription and summaries on it

- **Status:** In review
- **Milestone:** M6
- **Requirements:** §12 (performance), §17.1, §17.5, §18.1
- **Spec sections:** §16, §17.1, §18.1, §19.10, §19.11
- **Depends on:** WI-023 (the device setting) · decisions OD-18 (Decided, ADR-0026)

## Outcome

An operator who runs NT2W on a Linux host with an NVIDIA GPU adds one Compose file to `.env`, runs `make up`, and the transcription worker and Ollama run on the GPU. Until now the transcription image carried PyTorch's CPU build only.

## In scope

- PyTorch's CUDA 13.2 build in a second dependency group of `asr/`, beside the CPU build, which stays the default (ADR-0026).
- A build argument in `backend/Dockerfile` that chooses the group.
- `compose.nvidia.yaml`: the CUDA build of the transcription image and GPU reservations for the transcription worker and Ollama.
- A log line that says which device the speech models run on.
- The setup guide, `.env.example`, the dependency baseline, the licence review, the release scripts and the specification brought into line.

## Out of scope

- Running it on an NVIDIA GPU: no GPU is available (ADR-0025). Speed, memory and the bfloat16 branch stay unmeasured until an operator runs the benchmark on one.
- AMD and Intel GPUs; Windows hosts.
- Publishing images: operators build their own (ADR-0022).
- Splitting one GPU between the two models with limits: each runs one job at a time by default.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The default stays as it was: every build and environment without the CUDA group gets the same PyTorch as before | unit and manual | `tests/unit/asr/test_torch_builds.py`: `cpu` is the default group, the two groups conflict and pin the same PyTorch, the project itself pins none, and only PyTorch comes from PyTorch's indexes. By hand: `uv lock --check`; `uv export` of the default groups lists `torch==2.15.0+cpu` on Linux and `torch==2.15.0` elsewhere, and no NVIDIA package; `uv sync --locked --dry-run` changes nothing in `asr/.venv` |
| C2 | The CUDA build installs PyTorch's CUDA 13.2 build | manual | The transcription image built with `compose.nvidia.yaml`; in it, `torch.__version__` is `2.15.0+cu132` and `torch.version.cuda` is `13.2` (as run, see Evidence: the finished image could not be produced on this machine) |
| C3 | The Compose file gives both containers the GPU, the worker the CUDA image and Ollama's hardening, and changes nothing else | integration | `tests/integration/test_nvidia_build.py`: `docker compose config` with and without the file |
| C4 | The operator can see which device the worker uses | manual | The setup guide names the log line the code writes when the models load |
| C5 | Every new package's licence is recorded | manual | The licence files inside the CUDA build, read; the licence review and the baseline |

## Approach

ADR-0026. uv dependency groups `cpu` (default) and `cuda`, declared as conflicting, so that one lockfile pins both and every existing command keeps the CPU build.

## Steps

1. The groups and the lock.
2. The Dockerfile argument and `compose.nvidia.yaml`; build the CUDA image.
3. The log line.
4. The documents: setup guide, `.env.example`, baseline, licence review, release scripts, specification, registers.

## Progress

2026-12-11: built on `wi-035-nvidia-gpu`, from main while WI-034 (PR #8) waits; to be rebased on main once that is merged (ADR-0025 and `docs/operations/benchmark.md` come from it). After the rebase, the setup guide's NVIDIA paragraph should point to `docs/operations/benchmark.md` for timing videos on the host (left out until then, because the release-documents test checks that every file the guide names exists).

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-11, on the owner's Mac (arm64, Rancher Desktop).

- **`make check`**, after the last change: format, lint, strict types, backend 1652 passed, frontend 252 passed, API types and version manifest current.

- **C1.** `cd asr && uv lock --check`: resolved 109 packages. `uv export --locked` (default groups): `torch==2.15.0 ; sys_platform != 'linux'`, `torch==2.15.0+cpu ; sys_platform == 'linux'`, and no `nvidia-`, `cuda-` or `triton` package. `uv sync --locked --dry-run`: "Would make no changes". `tests/unit/asr/test_torch_builds.py`: 3 passed; with `default-groups = ["cuda"]` the first fails.
- **C2.** `uv export --no-default-groups --group cuda`: `torch==2.15.0+cu132`, cuda-toolkit 13.2.2, 15 `nvidia-*` packages, triton 3.9.0. `uv sync --locked --no-dev --no-default-groups --group cuda` in a container of the pinned `python:3.15.2-slim-trixie` base: `2.15.0+cu132 13.2 False` (`torch.__version__`, `torch.version.cuda`, `torch.cuda.is_available()`; no GPU here), environment 5.6 GB. A BuildKit build of `backend/Dockerfile` with `TORCH_BUILD=cuda` ran every step of the `asr-build` stage (`+ torch==2.15.0+cu132`, then nt2w), and failed at the last step, the copy into the `asr` stage: "no space left on device" (the Docker VM's 98 GB disk, mostly other projects' images). The 12 GB layer it left was removed, and the running stack checked healthy afterwards. **The finished CUDA image was not produced, and the image was not started.** Two environment problems met on the way, neither from this change: builds on this machine resolve DNS slowly (about 4 s a name inside a build, so uv's downloads time out; the unchanged CPU build failed the same way), worked around for these runs with `--add-host` for the package hosts; and the disk.
- **C3.** `tests/integration/test_nvidia_build.py`: 2 passed; without the worker's `cap_drop` the first fails. `docker build --check`: no warnings.
- **C4.** The log line `speech models loading` with `device` and `dtype` (`transformers_models.py`); the setup guide names it and says it appears with the first job.
- **C5.** Each x86_64 wheel's metadata and licence file, read from PyPI by range requests: 14 `nvidia-*` packages declare `LicenseRef-NVIDIA-Proprietary`, `nvidia-cusparselt-cu13` "NVIDIA Proprietary Software"; cuda-toolkit has no files; triton MIT. Recorded in the baseline and the licence review (finding 16); `make third-party-notices` and `make version-manifest` rerun.
- **Scan.** Trivy 0.77.0, `fs --include-dev-deps` on `asr/` (the lockfile scan of `make scan`): lists torch `2.15.0`, `+cpu` and `+cu132`, the 15 `nvidia-*` packages, cuda-toolkit and triton. The vulnerability gates were not run.
- **Reviews.** security-reviewer: (1) the GPU reservation gives the worker that reads downloaded media the NVIDIA driver's devices, without the hardening Ollama has: fixed, `cap_drop: [ALL]` and `no-new-privileges` on the worker in `compose.nvidia.yaml`, and the setup guide asks the operator to follow NVIDIA's security bulletins; `count: all` kept, since a host with several GPUs gives them all to NT2W unless the operator says otherwise; (2) the hand scan named only the CPU image: fixed in `scripts/scan.sh` and the setup guide; (3) the setup guide named a log line that does not exist: fixed. change-reviewer: (1) the same log line, and that it appears only with the first job: fixed; (2) the documents said "built" for an image that was not produced: reworded in the ADR, the spec and OD-18; (3) `NT2W_TRANSCRIPTION_DEVICE=cuda` does not stop start-up, each job fails instead: corrected in the ADR and the setup guide (checking the device at start-up would be a behaviour change, not made here); (4) nothing checked that the two groups pin the same PyTorch: `test_torch_builds.py`; (5) stale references (ADR's affected sections, §19.10, `version-manifest.sh`'s comment): fixed; (6) "add the file to the profiles": reworded. C3 got a test as suggested.

## Follow-ups

- The first operator with an NVIDIA GPU: run the benchmark, re-measure the 60-second chunk limit (spec §19.10), and say whether Ollama finds the GPU under `cap_drop: [ALL]`. Not verified: that NVIDIA's libraries of CUDA 13.3 to 13.5 (cuBLAS, nvJitLink) run on a driver that supports only 13.2.
- The base `transcription-worker` service (CPU) could take the same `cap_drop` and `no-new-privileges`; left as it is here, since it cannot be started on this machine to check.
- Checking `NT2W_TRANSCRIPTION_DEVICE` when the worker starts, rather than with its first job.
