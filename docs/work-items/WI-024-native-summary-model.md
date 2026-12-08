# WI-024: The summary model's server can run natively on a Mac, on its GPU

- **Status:** In review
- **Milestone:** M6 (slice 9)
- **Requirements:** FR-11 (unchanged behaviour); spec §17.5, §17.9
- **Spec sections:** §17.1, §17.5, §18
- **Depends on:** WI-017, WI-023 · ADR-0006 (the summary model is an operator setting), ADR-0013 (the `ollama` service; "an Ollama the operator runs elsewhere, for example natively on a Mac")

## Outcome

An operator on a Mac runs Ollama outside Docker, on the Mac's GPU, and `make up` and `make down` start and stop it with the rest of the stack. Nothing changes for an installation that keeps Ollama in its container or runs it elsewhere.

## Why

The owner asked why summaries took so long (2026-12-09). The container's Ollama runs on the CPU, because Docker on a Mac cannot reach the GPU, capped at 4 CPUs and 8 GB. Each call read the prompt at about 110 tokens a second and wrote at about 17, so one call took about a minute, and a long transcript takes one call per part plus one for the summary. Worse, the server's prompt cache (about 680 MB per prompt, up to 8 GiB) pushed the container past its 8 GB limit after four or five calls: the kernel killed the model's runner, the call failed with HTTP 500, and the whole summary was retried from the start.

## In scope

- `compose.native-summary-model.yaml`: sets the worker's `N2WATCH_SUMMARY_BASE_URL` to `http://host.docker.internal:51434/v1`. Chosen through `COMPOSE_FILE` in `.env`, as the native transcription worker is (`.env.example`); `ollama` then stays out of `COMPOSE_PROFILES`.
- `scripts/summary-model-native.sh start | stop`, run by `make up` (first, so that the model is ready before the worker starts) and `make down` (last): its own `ollama serve` on 127.0.0.1:51434, apart from the Ollama app's server on 11434, with `OLLAMA_CONTEXT_LENGTH` set to `N2WATCH_SUMMARY_CONTEXT_TOKENS` (ADR-0006) and the model kept loaded until it stops. It pulls `N2WATCH_SUMMARY_MODEL` if this machine lacks it and loads it, also when the server already runs, so that `make up` after a failed pull or a changed model puts it right. A server that cannot start, or another server on the port, fails `make up`; a model that cannot be pulled or loaded only warns, and the stack starts: summaries wait for the model (ADR-0013), as when none is set. `make summary-model-log` follows its log in `.local/`.
- The container's memory problem above, for installations that keep Ollama in Docker (added at the owner's request, 2026-12-09): `LLAMA_ARG_CACHE_RAM=0` on the `ollama` service, and on the native server too, so that both run alike. The runner's prompt cache only helps a prompt that starts like an earlier one, and parts of a transcript do not: the log showed 6 to 7 % similarity against the 10 % it needs. Turning it off, rather than raising the 8 GB limit, keeps the memory at what the model needs. Ollama 0.40.21 has no setting of its own for it, but passes `LLAMA_ARG_*` variables to its llama.cpp runner, which reads them as its options.

## Out of scope

- Running the server as a service (launchd) with restarts.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | With the override the worker's summary address is the native server's, through host.docker.internal; without it, the container's; no port is published | integration | `tests/integration/test_native_summary_model.py::test_c1_…` |
| C2 | When `.env` chooses it, `make up` starts the server with the worker's context length and nothing else from `.env`, pulls the model only if it is missing, loads it, and starts once; a failed pull warns, the stack starts, and the next `make up` pulls and loads; `make down` stops it with SIGTERM; a server that cannot start, or another on the port, fails `make up` with the reason; otherwise `make up` leaves it alone | integration, and manual | `tests/integration/test_native_summary_model.py::test_c2_…` (stand-ins for `ollama` and `curl`); a run on the owner's Mac (Evidence) |
| C3 | Summaries are written by the native server, faster than in the container | manual | Evidence |
| C4 | The `ollama` service, and the native server, keep no prompt cache, so that the container stays within its memory limit through any number of calls | integration, and manual | `tests/integration/test_compose_summary_context.py::test_ollama_keeps_no_prompt_cache_that_would_outgrow_its_memory_limit`, `test_native_summary_model.py::test_c2_…_make_down_stops_it`; a load run against the container (Evidence) |

## Trade-off

Ollama's API has no login. In Docker it sits on a network that only `worker` joins (ADR-0013). Natively it listens on 127.0.0.1 only, but any process on the Mac, and any container through host.docker.internal, could reach it, the native transcription worker included. On a developer's own Mac that is acceptable; a shared server keeps the container.

## Evidence

- 2026-12-09, the owner's Mac (M4 Max, 64 GB), Ollama app 0.40.21 installed, `qwen3:4b-instruct` already in `~/.ollama`: `make up` with `COMPOSE_FILE=compose.yaml:compose.native-transcription.yaml:compose.native-summary-model.yaml` and no profiles started the server, did not pull, and loaded the model (`ollama ps`: 100% GPU, context 8192, until "Forever"); no `ollama` container. The worker's `N2WATCH_SUMMARY_BASE_URL` was `http://host.docker.internal:51434/v1`.
- C3: the next summary's calls took 9.3 s, 9.7 s and 10.0 s for prompts of 4,705, 4,058 and 4,225 tokens: the prompt read at about 870 to 920 tokens a second and the reply written at about 82, against about 60 s a call (110 and 17 tokens a second) in the container. The two summaries whose first attempts had failed in the container (HTTP 500, runner killed) succeeded on their second, natively, in 77 s and 87 s for the whole video; all 16 calls answered 200.
- Review (change-reviewer, 2026-12-09): a second `make up` skipped the pull and load when the server already ran; another server on the port passed for ours; a failed pull stopped the whole stack. All three fixed, each with a test; then a second `start` against the running server reported it and loaded the model again.
- C4, 2026-12-09: the `ollama` container (4 CPUs, 8 GB), `LLAMA_ARG_CACHE_RAM=0`, `qwen3:4b-instruct`, given six different prompts of 3,817 tokens each in a row: the runner logged `prompt cache is disabled`; every call answered, in 20 to 21 s (about 186 tokens a second); the container's memory stayed at 4.00 GiB after each of the six, and the runner was neither killed nor reloaded. Before, the same container went from about 4.2 GB by about 680 MB a call and the runner was killed at the fifth.
- The Ollama app's window came forward on each `make up` (owner, 2026-12-09). On a Mac the `ollama` command, finding no server, opens the app: `OLLAMA_HOST=127.0.0.1:51499 ollama list` against a port with no server turned the hidden app visible. The script now asks whether a server answers with curl, and uses the `ollama` command only once its own server answers; the stand-in for `ollama` notes any command that finds no server, and the test fails on it. After the change, with the app hidden, `make down` and `make up` left it hidden.
- `make check`, 2026-12-09: format, lint and types pass; 1,405 tests pass, the native scripts' included (now 9 for this one); 4 fail in `tests/integration/discovery/test_initial_sync.py`, untouched here: their fixed upload dates fall outside the initial sync window, which `discovery/windows.py` counts from today's real date, since the date in Asia/Singapore became 2026-12-09. A separate fix.
