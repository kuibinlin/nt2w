# WI-035: An operator with an NVIDIA GPU runs transcription and summaries on it

- **Status:** In progress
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
| C1 | The default stays as it was: every build and environment without the CUDA group gets the same PyTorch as before | manual | `uv lock --check`; `uv export` of the default groups lists `torch==2.15.0+cpu` on Linux and `torch==2.15.0` elsewhere, and no NVIDIA package; `uv sync --locked --dry-run` changes nothing in `asr/.venv`; the default `make check` passes |
| C2 | The CUDA build installs PyTorch's CUDA 13.2 build | manual | The transcription image built with `compose.nvidia.yaml`; in it, `torch.__version__` is `2.15.0+cu132` and `torch.version.cuda` is `13.2` |
| C3 | The Compose file gives both containers the GPU and the worker the CUDA image | manual | `docker compose config` with the file: the build argument, the image name and the `nvidia` device reservations for `transcription-worker` and `ollama` |
| C4 | The operator can see which device the worker uses | manual | The setup guide names the log line; the line is written before the models load |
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

- [ ] Every criterion has a passing test (or a dated manual check)
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
