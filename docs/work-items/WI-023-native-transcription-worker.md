# WI-023: The transcription worker can run natively on a Mac, using every core or its GPU

- **Status:** Done
- **Milestone:** M6 (slice 5, benchmark groundwork)
- **Requirements:** FR-09 (unchanged behaviour); spec §19.10 (native worker on a Mac), §17.9 (capacity)
- **Spec sections:** §17.1, §17.5, §17.9, §19.10
- **Depends on:** WI-014, WI-017 · ADR-0001 (transformers), ADR-0013 (worker roles, asr profile)

## Outcome

An operator on a Mac can run the transcription worker outside Docker, with one command, against the stack running in Docker, so that it can use every core, or the Mac's GPU, which a container cannot. Nothing changes for an installation that keeps the worker in its container.

## Why

The owner's first real run (WI-017 evidence, 2026-12-08): in its container, with 4 CPUs and no GPU, the worker transcribed a 24-minute English video at about 0.9× real time. Docker on macOS cannot reach the Mac's GPU. Spec §19.10 plans a native worker for Macs; Dongle measured about 12× real time with MLX there.

## In scope

- `compose.native-transcription.yaml`: publishes PostgreSQL and Redis on 127.0.0.1 only (ports 55432 and 56379), used only when asked for.
- `COMPOSE_FILE=compose.yaml:compose.native-transcription.yaml` in `.env` (documented in `.env.example`), so that the usual `make up` and `make down` use that file too and also start the worker in the background and stop it (`make transcription-log` follows its log); and `make transcription-worker-native`, the worker in a terminal, (`scripts/transcription-worker-native.sh`): the same program as the container's worker (`worker_main transcription`), from the `asr/` environment, with the settings `compose.yaml` gives that worker, read from `.env`, never the notification key; the addresses are 127.0.0.1 and the log is for a terminal. It refuses to start while the container's worker runs. It needs FFmpeg on the machine.
- `NT2W_TRANSCRIPTION_DEVICE=mps`: the Mac's GPU through PyTorch. After the owner's measurement and timestamp check, `auto` takes it when there is no CUDA GPU (owner's decision, 2026-12-08); in Docker on a Mac PyTorch sees no GPU, so the container stays on the CPU.

## Out of scope

- The MLX backend (step 2 of the owner's plan): a second adapter behind `SpeechModels`, with new dependencies and an ADR; it waits for the owner's approval of `mlx` and `mlx-qwen3-asr`.
- Running the native worker as a service (launchd) with restarts: it runs in a terminal.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | `mps` is a device the operator can ask for; asking for a GPU PyTorch cannot use fails the first job with the variable's name, as `cuda` does (checking at start-up would import PyTorch before any job needs it); `auto` takes CUDA, else `mps`, else the CPU | unit | `tests/unit/asr/test_transformers_models.py::test_choose_device`, `::test_asking_for_a_missing_gpu_raises_a_transcription_error` |
| C2 | Without the override only the frontend publishes a port; with it, PostgreSQL and Redis are published on 127.0.0.1 only | integration | `tests/integration/test_compose_native_transcription.py` |
| C3 | The native worker gets the container worker's settings and 127.0.0.1 addresses, never the notification key; it refuses to start beside the container's worker, or with a password that cannot go into a URL | integration, and manual | `tests/integration/test_native_transcription.py` (the script with stand-ins for `uv` and `docker`); and a run with no reachable stack (below) |
| C4 | A real job transcribes natively, with the speed recorded on CPU and on `mps` | manual, by the owner | Steps under "Measuring" |
| C5 | When `.env` chooses the native worker, `make up` starts it in the background, one at a time, and `make down` stops it with SIGTERM, so that its job is given back; otherwise `make up` leaves it alone | integration, and manual | `tests/integration/test_native_transcription.py::test_c5_…`; a run with the real worker (Evidence) |

## Approach

Where the worker runs is deployment, not code: the job protocol (leases, heartbeat, fencing) already lets any worker that reaches PostgreSQL and Redis take a `process_video` job, once. The script builds the two addresses from the passwords in `.env` (never printing them; they live in the environment, not on a command line) and exports only the settings `compose.yaml` gives the container's worker (`NT2W_TRANSCRIPTION_*`, `NT2W_DOWNLOAD_*`, `NT2W_JOB_*`, `NT2W_LOG_LEVEL`); a value already set in the shell wins. The process that handles downloaded media therefore never holds the notification key (ADR-0013). It rebuilds the `asr/` environment's copy of the backend each start, so the worker runs the code as it is.

## Measuring (C4, for the owner)

1. Let the container's current job finish, then stop that worker: `docker compose --profile asr stop transcription-worker`.
2. In `.env`: `COMPOSE_FILE=compose.yaml:compose.native-transcription.yaml`, and `COMPOSE_PROFILES=ollama` if the summary model runs in the bundled Ollama; then `make up`.
3. In a terminal: `make transcription-worker-native`. The first job downloads the models into `~/.cache/huggingface` (about 3.5 GB).
4. Read the `chunk transcribed` lines: `seconds` against `audio_seconds` is the speed. Then stop it (Ctrl+C), set `NT2W_TRANSCRIPTION_DEVICE=mps` in `.env`, and run the next video the same way.
5. Back to the container: Ctrl+C, take `COMPOSE_FILE` out of `.env`, add `asr` to `COMPOSE_PROFILES`, and `make up`.

## Progress

2026-12-08: built and checked as below. C4 measured by the owner: about 7× real time on the CPU and about 18× on `mps`, against 0.9× in the container. The owner checked the `mps` transcript's timestamps against the video: correct. `auto` now takes `mps` on a Mac. At the owner's request the separate `make up-for-native-transcription` gave way to `COMPOSE_FILE` and `COMPOSE_PROFILES` in `.env`, read by Compose itself, so that `make up` and `make down` cover the whole setup; the browser tests set both for their own stack. Then, also at the owner's request, `make up` starts the native worker in the background when `COMPOSE_FILE` names the override (its process ID and log in `.local/`), and `make down` stops it first: one command each way (C5).

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Evidence

- `uv sync --locked --project asr` on the owner's Mac (M4 Max, 16 cores, 64 GB): Python 3.15.2, torch 2.15.0, transformers 5.26.0; `torch.backends.mps.is_available()` is true; PyTorch uses 12 threads.
- **C4, CPU, 2026-12-08 (owner's run):** native on the M4 Max, `NT2W_TRANSCRIPTION_DEVICE` unset (so `auto`: the CPU; PyTorch uses 12 threads), Qwen3-ASR-0.6B and the aligner in float32, an English video of 29 chunks. Chunks 1 to 5: 269 s of audio in 37.8 s, about **7.1× real time** (6.6 to 8.4 s per chunk of 50 to 57 s). Loading the models took 47.3 s, once per worker. On the same machine the container (4 CPUs) ran at about 0.9× (WI-017). The transcript's text and timings are still to check against the video (AC-09).
- **C4, `mps`, 2026-12-08 (owner's run, `NT2W_TRANSCRIPTION_DEVICE=mps` confirmed by the owner):** the same Mac's GPU through PyTorch, float32, an English video of 66 chunks (about an hour). Chunks 1 to 33: 1,827 s of audio in 88.7 s, about 20.6×. The whole transcription, from the models being ready to the transcript built, took 200.7 s: about 18× real time. The time per chunk rose from about 2.4 s (chunks 1 to 23) to about 3.3 s (chunks 24 to 65, at most 4.1 s) and stayed there, which looks like the machine's sustained speed, not growth; the next videos will show. Loading the models took 5.6 s (already on disk). 533 segments, English; the job succeeded. No unsupported-operation errors on `mps`.
- **Timestamps on `mps`, 2026-12-08 (owner, by hand):** timestamps spread over the hour-long English video, opened in NT2W and played on YouTube, landed on the words shown: correct. On this the owner decided that `auto` takes `mps` on a Mac.
- C3, 2026-12-08: the script started the worker with no published ports: `worker started` (role transcription), then `receiving jobs failed; starting again` each second, refused at 127.0.0.1. Nothing downloaded; stopped by hand.
- C5, 2026-12-08: with the stack down, `scripts/transcription-worker-native.sh start` started the real worker in the background (`worker started`, then `receiving jobs failed` at 127.0.0.1, nothing taken); a second `start` said it was already running; `stop` took 1.0 s, the log ended with `worker stopped`, and no worker process was left. The C5 tests each fail when their behaviour is removed (the `.env` check, SIGTERM replaced by SIGKILL, the one-at-a-time check), checked 2026-12-08.
- Review of C5 (change-reviewer, fresh context), 2026-12-08:
  - **Fixed, real:** with `COMPOSE_PROFILES=ollama` in `.env`, `make db-reset` (`down --volumes`) would also delete the Ollama model volume (reproduced with a throwaway project). It now removes the database and Redis volumes by name.
  - **Fixed:** a worker started in a terminal did not stop `make up` from starting a second one; the terminal run now records its process ID too, so `make up` leaves it be and `make down` stops it (`test_c5_make_up_does_not_start_a_second_worker_beside_one_in_a_terminal`). A worker that failed at start went unnoticed: `make up` now waits for `worker started` and otherwise fails with the end of the log (`test_c5_a_worker_that_cannot_start_fails_make_up_with_the_end_of_its_log`). The "already running" message says that changed code needs `make down` then `make up` (not restarted on its own: that would interrupt a transcription). A worker ending between the check and the signal no longer stops `make down` half-way. The stand-ins in the tests are explained.
  - Found while fixing: an ended but not yet collected process still answers `kill -0`, so `stop` could wait its 30 s for nothing; it now checks the process's command, as the pid check does.
- C1, C2, C3: the tests above pass. Each C3 test fails when its behaviour is removed (the script given every setting; the check for the container's worker taken out), checked 2026-12-08.
- `make check` after the last change: see the commit's hand-over.
- Review (change-reviewer, fresh context), 2026-12-08:
  - **Fixed, real:** the script passed the whole `.env` through `uv run --env-file`, so the native worker and its FFmpeg children held the notification key, which ADR-0013 keeps from the process that handles downloaded media. It now exports an allow-list, tested.
  - **Fixed:** nothing stopped the native and container workers running together (memory, skewed timings): the script refuses. Port overrides that the script did not read from the shell: removed, the ports are fixed. A missing or unusual password now stops the script with one line naming the variable, without printing the value. `choose_dtype`'s docstring and test name now say float32 on `mps` until measured; the GPU list reads as two plain lines.
  - **Reworded, not changed:** C1 said a missing GPU "stops start-up"; it fails the first job, as `cuda` already did.

## Follow-ups

- **AC-09 needs a Mandarin video** (the English half is checked, below).
- **MLX backend** (owner's step 2): not needed for now. PyTorch on `mps` (about 18×) is already above Dongle's MLX figure (about 12×, hardware not stated), and MLX would add two dependencies and an ADR. Reconsider only if a Mac's `mps` run is slow or wrong.
- **The time per chunk on `mps` rose by about a third within one video and held**: watch it over a few more videos.
- A worker that cannot reach Redis logs a full traceback every second; one line with the address would do.
