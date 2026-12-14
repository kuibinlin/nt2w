# NT2W

Self-hosted, multi-user YouTube monitoring: users follow channels, get automatic summaries, search transcripts by literal text and jump to the matching moment in the video.

**State of the repository:** milestones M1 to M5 are built (WI-001 to WI-024): accounts and administration, channels and subscriptions, discovery, scheduled and manual sync, download, transcription, summaries, the library, literal search, settings and notifications. Release readiness (M6) is under way: restart and recovery, operations, backup and restore, the security pass, retention and limits, the load test on synthetic data and the release documents are built and merged (WI-025 to WI-032); the host is the owner's Mac for now (ADR-0025), benchmarked with the SLOs the owner confirmed in `docs/operations/benchmark.md` (WI-034); an NVIDIA GPU build exists and first ran on an RTX 3060 on 2026-12-13 (ADR-0026, WI-035); the default summary model is qwen3:4b-instruct (ADR-0027); the exit gate of M6 is met (WI-036); `docs/roadmap.md` has the status of each slice. `backend/` (FastAPI, SQLAlchemy, Alembic, Taskiq workers), `asr-env/` (the transcription environment), `frontend/` (Next.js), PostgreSQL and Redis run with `docker compose`. Layout: ADR-0003.

## Where the truth is

| Question | Document |
|---|---|
| What must the product do? | `docs/NT2W_Production_Spec_v0.5.md` (the specification) |
| What should the interface feel like, on a phone and a desktop? | `docs/ux/design-brief.md`; known problems in `docs/ux/findings.md` |
| What is decided, and what is not? | `docs/adr/`, `docs/open-decisions.md` |
| What is built in which order? | `docs/roadmap.md` |
| What is being built now? | `docs/work-items/WI-NNN-*.md` |
| Which test proves which requirement? | `docs/traceability.md` |
| Why do we work this way? | `docs/process/sdlc.md` |

If two documents disagree, an accepted ADR wins over the specification, and the specification wins over a work item. Disagreement is a defect: raise it.

### Specification section map

The specification is long; start here and read the sections you need, in full.

| § | Content | § | Content |
|---|---|---|---|
| 2 | Stack and what is confirmed | 12 | Non-functional requirements |
| 3 | FR-01, FR-02: accounts, sharing, isolation | 13 | Acceptance criteria AC-01 to AC-33 |
| 4 | FR-03 to FR-06: channels and sync | 14, 15 | Milestones; out of scope |
| 5 | FR-07, FR-08: pipeline, idempotency | 16 | Remaining decisions and release gates |
| 6 | FR-09, FR-10: ASR and transcripts | 17 | Technical design: auth 17.2, queue 17.3, scheduler 17.4, ASR 17.5, search 17.6, notifications 17.7, operations 17.8 |
| 7 | FR-11: summaries | 18 | Dependency and runtime baseline |
| 8 | FR-12 to FR-14: search and links | 19 | Lessons from Dongle (transcription, alignment) |
| 9 | FR-15, FR-16: notifications | 20 | Revision history |
| 10, 11 | Data model; pages and API | | |

## What matters most

1. **Readability.** Someone new reads a file once and understands it. When clean and readable pull apart, choose readable. The standard is `.claude/rules/code-style.md`.
2. **Modular, extensible, configurable, through clear edges.** Features keep to themselves behind a small surface; what the specification says will vary has one seam; what an operator tunes is a typed setting. No machinery beyond that.
3. **The simplest thing that meets the need.** No speculative abstraction, option, layer or dependency.
4. **Proof before "done", and a look before advice.** Run the checks, read the output, look at the page. Before recommending a change, read what is already there (the settings, the tests, the configuration) and say what was checked.
5. **Judgment over ceremony.** The rules here are few and each has a reason. Where one makes the result worse, say so and do the sensible thing.

## How much process

| Kind of change | Examples | What it needs |
|---|---|---|
| Small fix | Typo, link, comment; no change in behaviour | Do it, run the checks |
| Fix | A bug; UI polish from `docs/ux/findings.md` | A test that reproduces it (or a before-and-after screenshot for something purely visual), the fix, `/done-check` with one reviewer |
| Work item | A slice of the roadmap | `/work-item` → build → `/done-check` |
| Risky work item | Authentication and sessions, the access rule, job claiming and leases, migrations that touch data, anything that writes transcript timestamps | As above, plus: walk the owner through the approach first, write the failure-case tests first, and run the specialist reviewer |

When unsure, use the heavier row.

## Boundaries

**Ask the owner first**

- A choice an open decision covers (`/adr`), and any change to what the product must do.
- A dependency, image, model or tool the specification does not list; a new service or container (`/dependency`).
- A migration that drops or rewrites data; deleting or weakening a test; changes to CI or to `.claude/` (propose those in the lessons step of `/done-check`).
- Anything that leaves this machine: pushing, opening a pull request, sending a real notification, downloading from YouTube beyond a single test video.
- Committing and merging happen when the owner asks.

**No need to ask each time** (owner's decision, 2026-12-07)

- Editing the specification to record a decision already taken or to correct it against evidence: use `/spec-change`, keep it in its own commit, and list the edit at hand-over.
- Installing a package the specification lists: use `/dependency`, pin it, record it.

**Never**

- Change the stack of spec section 2, or build what section 15 puts out of scope: no embeddings, RAG or semantic search, no AI chat, no stored audio or video, no sources other than YouTube, no WhatsApp or WeChat.
- Read, print, log or commit secrets. Use placeholders in examples.
- Invent a timestamp, a version number, a measurement or a test result, or report a check as passing without running it in this session.
- Edit or run the Dongle repository, or read its secrets.
- Force-push or rewrite published history.
- Add a `Co-Authored-By` line, or any mention of Claude or AI authorship, to a commit or pull request. Commit as the repository's configured author (a GitHub noreply address); never pass `--author`, change `user.email` or skip the hook with `--no-verify`.

`.claude/settings.json` backs a few of these with deny and ask rules and runs the format hook, and CI will back more once the skeleton exists. Those are a safety net, not a guarantee: a pattern on a command line can be sidestepped, so the rule still has to be followed.

## How work flows

1. `/work-item` picks the next unblocked slice and writes a short work item; the owner approves it.
2. On a branch `wi-NNN-short-name`: explore, confirm the plan, implement in small steps, each with its test. Tidy code you touch when it helps the reader, separately from the behaviour change.
3. `/done-check` runs the checks, proves each criterion, re-reads the change for readability, gets an independent review sized to the risk, and proposes what the session taught.
4. The owner reviews and merges.

Start each work item in a fresh session from its written work item and Progress note. If two corrections in a row have not fixed a problem, stop, restate it from the work item, and start again from a clean context.

## Rules that hold everywhere

Area rules load from `.claude/rules/` when files in that area are opened. These few apply to everything:

- **Access is decided on the server, in the query**, for every operation that returns or changes data, including counts and search.
- **Shared content, private settings.** Channels, videos, transcripts and summaries are shared and processed once; subscriptions, schedules, destinations and preferences are per user and never leak.
- **PostgreSQL is the truth; Redis carries messages.** Download, ASR and summary are never repeated for a video that already has the result.
- **Timestamps are real:** integer milliseconds from aligned tokens, never estimated.
- **Outside text is untrusted:** data in prompts, escaped text on pages.
- **Tooling:** uv for Python; fnm and pnpm for Node; `docker compose` v2. A hook formats each file after it is edited, once the formatters are installed; do not format by hand.

## Commands

Prerequisites: uv, fnm (with `fnm env --use-on-cd`), pnpm, Docker with `docker compose` v2, and jq (for the stack test). Versions: `docs/dependency-baseline.md`. Run everything from the repository root; `make help` lists the targets.

- **After cloning, once:** `git config user.email <id>+<name>@users.noreply.github.com`, then `make install` (locked installs, `core.hooksPath` set to `.githooks`, and a `.env` with a random database password). The `commit-msg` hook rejects a message that is not one line, any co-author line, and an author address that is not a GitHub noreply one; the `pre-commit` hook runs `.pre-commit-config.yaml` (file hygiene, gitleaks, Ruff, Prettier) on the staged files.
- **The check, before every commit:** `make check` (format check, lint with import boundaries, strict types, all tests, API types up to date). Separately: `make format-check`, `make lint`, `make types`, `make test`. `make format` formats everything.
- **Tests:** `make test` runs backend unit and integration tests (PostgreSQL from Testcontainers, so Docker must be running) and frontend Vitest tests. One backend test: `cd backend && uv run pytest tests/unit/core/test_settings.py`; an integration test run this way needs the two variables the Makefile exports, `DOCKER_HOST=$(docker context inspect --format '{{.Endpoints.docker.Host}}') TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock`, or Testcontainers cannot mount the Docker socket. End to end: `make stack-test` (clean clone, install, stack up, checks, tear down). By hand, against the real service, after its dependency changes: the scripts in `backend/tests/live/`.
- **The stack:** `make up` (frontend on http://127.0.0.1:3000, health at `/api/health`), `make down`. The `migrate` job applies migrations before the API starts. Transcription and Ollama run only behind Compose profiles, chosen by `COMPOSE_PROFILES` in `.env` (and `COMPOSE_FILE` for the native transcription worker and the native summary model on a Mac, which `make up` then starts in the background and `make down` stops; their logs: `make transcription-log`, `make summary-model-log`; see `.env.example`); the default stack, the stack test and the browser tests never build them; the operator's settings for them are in ADR-0013.
- **First administrator:** with the stack up, `make create-admin ADMIN_USERNAME=<name> ADMIN_EMAIL=<address>` asks for the password; it refuses once an administrator exists.
- **Migrations:** one revision until a deployment's data must be kept (ADR-0004): edit `backend/migrations/versions/0001_initial.py`, then `make db-reset` (deletes the local database).
- **API types:** after changing a route or schema, `make api-types` regenerates `frontend/src/shared/api/schema.ts` from the OpenAPI schema; `make check` fails while it is out of date.
- **Reports:** `make criteria` lists acceptance criteria that no test names.
- **Backups** (`docs/operations/backup-and-restore.md`): `make backup` takes a dump now; `make restore BACKUP=<file>` replaces the database with one and empties Redis; `make backup-key KEY_BACKUP=<file>` and `make restore-key KEY_BACKUP=<file>` write and read the notification key, encrypted with a passphrase, kept apart from the dumps.
- **Scans** (Docker): `make scan` checks the lockfiles and images for known vulnerabilities with a fix, with Trivy (exceptions in `.trivyignore.yaml`); `make sbom` writes a CycloneDX bill of materials for each image to `.local/sbom/`.
- **Load test** (Docker, not in CI): `make load-test` seeds 100 accounts and 5,000 subscriptions of made-up data into a throwaway stack and measures latency, isolation and queue lag; results in `docs/operations/load-test-results.md`. With the stack up, `make pipeline-timings` prints how long each video took to download, transcribe and summarise; the benchmark and SLOs built from both are in `docs/operations/benchmark.md`.
- **Release documents** (`docs/release/`, `docs/operations/setup.md`): `make version-manifest` rewrites `docs/release/version-manifest.md` after a lockfile, image or interpreter changes (`make check` fails until it is current); `make third-party-notices` rewrites `THIRD_PARTY_NOTICES.md` at each release (needs `cd asr-env && uv sync --locked`).
- **Browser tests and screenshots** (Docker; Playwright runs in its pinned image, nothing is installed on the host): `make browser-test` starts a throwaway stack of its own (compose project `nt2w-browser-test`, port 3902) with a made-up administrator, signs in, and checks the pages at 375 px and 1440 px, including axe at WCAG 2.2 AA; `make screenshots` writes both widths, light and dark, to `frontend/screenshots/` (not committed). New UI pieces: `cd frontend && pnpm exec shadcn add <component>` (writes to `src/shared/ui`).

## Skills and agents

| Use | For |
|---|---|
| `/work-item` | Starting or continuing a slice of the roadmap |
| `/done-check` | Verifying before anything is handed over |
| `/merged` | Cleaning up after the owner has merged a pull request |
| `/tidy-check` | Reviewing a folder, a file or the configuration for correctness and order, before changing it |
| `/ux-review` | Recording interface feedback and reviewing a page |
| `/adr`, `/spec-change` | Recording a decision; editing the specification |
| `/dependency` | Adding or changing a package, image, tool or model |
| `change-reviewer` | Every work item and fix: does it do what was asked, would the tests notice, can a newcomer read it |
| `security-reviewer`, `reliability-reviewer` | Risky areas only |
| `ux-reviewer` | A page or task, from screenshots |
| `dongle-researcher` | How Dongle does something |

## Dongle

The owner's earlier project, normally at `../dongle`: YouTube audio → Qwen3-ASR → forced alignment → timed sentences, for Mandarin only. Spec section 19 records what to reuse and what must be adapted. Its stack choices are not NT2W's.

## Writing in this repository

- British spelling and short declarative sentences in documents, as in the specification.
- `FR-`, `AC-`, `OD-`, `WI-`, `UX-` and ADR numbers are permanent: never renumbered, never reused.
- **Commit messages are one line**: Conventional Commits, naming the work item and criteria, as in `feat(search): match phrases across segments (WI-023, AC-14)`. No body and no trailers; the detail belongs in the work item.
- **A pull request is its title**: one plain sentence that says what changed and names the work item or ADR, as in `Backups leave no empty unnamed volume behind (ADR-0023)`. The description stays empty. The merge squashes the branch, so the title is the commit on `main`; the evidence goes in the work item and the hand-over report.
