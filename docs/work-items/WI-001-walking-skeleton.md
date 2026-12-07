# WI-001: `docker compose up` serves a health check from the web through the API to PostgreSQL

- **Status:** In progress
- **Milestone:** M1
- **Requirements:** none directly; §12 (operations, maintainability), §17.1, §17.8, §18, §18.2, §18.5
- **Spec sections:** §2, §12, §17.1, §17.8, §18 (with 18.1, 18.2, 18.5); `docs/process/sdlc.md` sections 5 and 11
- **Depends on:** decisions OD-04, OD-32, OD-33 (Confirmed 2026-12-07), ADR-0001 (the `asr/` environment exists in the layout, not yet in code)

## Outcome

A developer clones the repository, runs one install command and one start command, and a request to the web address returns the API's health, which includes a live answer from PostgreSQL. One check command tells them whether their change is formatted, linted, typed and tested; a pre-commit hook and CI stop a badly formatted file, a lint error or a secret before it lands.

## Owner's choices (2026-12-07)

- The roadmap slice is built as one work item, not split.
- Pre-commit is set up first, with the **pre-commit framework**.
- Secret scanning uses **gitleaks**, run from a Docker image pinned by digest (pre-commit now, CI later). Approval for `/dependency`.
- Same-origin routing by a **Next.js rewrite** of `/api/*` to the API; no proxy container.
- Integration tests get PostgreSQL from the **Testcontainers** library. Approval for `/dependency`.

## In scope

- **Pre-commit, first:** `.pre-commit-config.yaml` run by a pinned pre-commit from `.githooks/pre-commit` (the framework will not install its own hook while `core.hooksPath` is set). Hooks: whitespace and file hygiene, gitleaks on staged changes, and, once each project exists, Ruff and Prettier as local hooks that use the project's own pinned install, so each tool is pinned in one place.
- The package layout by feature for `backend/` and `frontend/`, recorded as an ADR (OD-33 fixes the principle; the ADR fixes the folders).
- `backend/`: Python project with uv, pinned to the Python version chosen under OD-04; FastAPI app with `GET /health`; async SQLAlchemy with psycopg 3; Alembic with one empty baseline revision; a minimal settings module holding the database address only.
- `frontend/`: Next.js App Router project with pnpm and a pinned Node version; a placeholder home page; a typed configuration module; the `/api/*` rewrite.
- `compose.yaml` with `frontend`, `api`, `postgres` and the one-shot `migrate` job; `api` starts only after `migrate` has succeeded. Dockerfiles for the backend image (used by `api` and `migrate`) and the frontend image. Images pinned by tag and digest, non-root, health checks, restart policies, resource limits.
- `.env.example`; local secrets in `.env`, which the install command creates with a random database password if it does not exist and never prints.
- Tool configuration as `docs/process/sdlc.md` section 5 sets it: Ruff, mypy strict with the Pydantic plugin, ESLint flat config with typescript-eslint, react-hooks and jsx-a11y, Prettier with the Tailwind plugin, Vitest, pytest with pytest-asyncio and Testcontainers.
- A `Makefile` with `install` (frozen installs, `core.hooksPath`, `.env`), `check` (format check, lint, types, tests, both projects), each of those separately, `up`, `down` and `stack-test` (the end-to-end check).
- Import boundaries: two or three contracts with import-linter in the backend and ESLint's own `no-restricted-imports` in the web (no plugin), run by `make check`.
- A script that lists acceptance criteria with no test naming them, run in CI as a report (most criteria have no test yet, so it does not fail the build).
- CI as a GitHub Actions workflow: frozen installs, the version check of uv, Python, Node and pnpm against the baseline (spec §18.2), pre-commit (including gitleaks), `make check` with PostgreSQL through Testcontainers, migrations from empty, container builds, the untested-criteria report.
- Every dependency, image and tool version through `/dependency`: exact pins, lockfiles committed, `docs/dependency-baseline.md` started.
- Proof that `.claude/hooks/format-on-edit.sh` formats an edited Python and TypeScript file.
- **Proposed to the owner, applied on approval:** allow rules in `.claude/settings.json` for the check commands, and path patterns in `.claude/rules/` brought into line with the real layout.
- `CLAUDE.md`: the state-of-the-repository line and the Commands section.

## Out of scope

- Typed settings beyond the database address, structured JSON logs, request IDs and redaction: M1 slice 2.
- The problem-details error format, pagination and generated wire types: M1 slice 3. The health response is not an error format and does not set one.
- Layout, navigation, design tokens, page states, screenshots and the accessibility check: M1 slice 4. The home page here is a placeholder that slice 4 replaces.
- Any table, account or session: M1 slices 5 to 7.
- Redis, the scheduler, the dispatcher and workers: M2. The `asr/` environment and the Ollama service: M3.
- Dependency and image vulnerability scanning, the SBOM and Renovate: M6 slice 4 ("Security pass").
- Branch protection on GitHub: a setting on the remote, for the owner.
- TLS and access from beyond this machine: the web port binds to 127.0.0.1 only. Recorded as a follow-up.

## Criteria and test plan

No numbered acceptance criteria or release-gate checks fall in this slice; the criteria are local.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | From a clean checkout, `make install` then `make up` brings the stack up, and `GET http://127.0.0.1:3000/api/health` returns 200 with the API and the database reported as up | end-to-end | `make stack-test`: copies the committed tree to a temporary folder, runs install and up, waits for health, requests the URL through the web container, tears down |
| C2 | When PostgreSQL is unreachable, `/health` answers 503 within a bounded time and says the database is down; it does not hang or raise an unhandled error | integration | Starts the app with a database address pointing at a closed port and checks status, body and elapsed time |
| C3 | With PostgreSQL reachable, `/health` answers 200 after running a real query | integration | Runs against a real PostgreSQL from Testcontainers |
| C4 | Migrations run once, as the `migrate` job, before `api` starts; the API never migrates; the baseline upgrades an empty database to head and downgrades back to base | integration + end-to-end | Integration: `alembic upgrade head` then `downgrade base` on an empty database. Stack test: `migrate` exited 0 before `api` started, and `alembic_version` holds the head revision |
| C5 | Only the web port is published, and only on 127.0.0.1; `api` and `postgres` are not reachable from the host | end-to-end | Stack test reads the published ports from `docker compose ps` and checks nothing else is published |
| C6 | Every image is pinned by tag and digest; every long-running container runs as a non-root user and has a health check | end-to-end | Stack test inspects `docker compose config` for `@sha256:` and `healthcheck`, and runs `id -u` in `web` and `api` |
| C7 | A missing or malformed database address stops the API at start-up with a message naming the variable; a missing API address stops the web server likewise | unit | pytest on the settings module; Vitest on the web configuration module |
| C8 | `make check` passes on the finished tree and fails on a format error, a lint error, a type error, a failing test and a broken import boundary, in each project | manual, dated | Introduce each fault in turn in `backend/` and `frontend/`, run `make check`, record the failing step, revert |
| C9 | The pre-commit hook rejects a commit that stages a badly formatted file or a fake secret, and accepts a clean one | manual, dated | Stage each case in a scratch commit, record the hook's verdict, revert |
| C10 | The format-on-edit hook formats an edited `.py` and `.tsx` file | manual, dated | Edit a file with deliberately bad formatting through Claude Code's Edit tool and read the result |
| C11 | Installs are frozen and every pin is recorded: `uv sync --locked` and `pnpm install --frozen-lockfile` succeed; each package, image and tool in the tree has a row in `docs/dependency-baseline.md` with version, source and licence | manual, dated | Run the installs from a clean checkout; compare the lockfiles' direct dependencies, the images and the tools with the baseline |
| C12 | `make install` sets `core.hooksPath` to `.githooks` | manual, dated | Unset it, run install, read `git config core.hooksPath` |
| C13 | The untested-criteria script lists exactly the `AC-` IDs in the specification that no test names | unit | Runs the script's function on a small synthetic specification and test tree |
| C14 | The CI workflow runs every step above and passes on the branch | end-to-end on GitHub | Needs a push, which the owner approves. Until then each CI step's command is run locally and the result recorded |

Failure cases tested: crash or interruption (C2, database down); bad input (C7, missing or malformed configuration; C9, a secret and a bad file). Wrong user and duplicate do not apply: there is no user and no data yet.

## Approach

**Order.** Pre-commit goes in before any code, so that every later commit passes through it. It starts with the hooks that need nothing installed (file hygiene, gitleaks) and gains Ruff and Prettier as each project lands.

**Same-origin routing.** The web server rewrites `/api/:path*` to the API on the private network (`API_INTERNAL_URL`), so the browser sees one origin and session cookies work later without CORS. The API's own routes carry no `/api` prefix. A reverse proxy (for TLS on a LAN) would be a new container and an ADR; not needed until access from beyond this machine is.

**Health.** One route, `GET /health`, runs `SELECT 1` with a short timeout and answers 200 or 503 with `{"status": …, "database": …}`. Compose's health check for `api` uses it; `frontend` gets its own trivial check. Readiness and liveness are not split until there is a reason.

**Migrations.** Alembic with an empty baseline revision, so that the `migrate` job and the "from empty" test have something real to run. `migrate` uses the backend image with a different command.

**Integration tests.** A session-scoped pytest fixture starts PostgreSQL with Testcontainers from the same pinned image as `compose.yaml`; each test gets a clean database. CI runs the same tests the same way.

**Versions.** OD-04: Python 3.15.2 and PostgreSQL 19.0 if every dependency installs and the tests pass on them; otherwise 3.14.10 and 18.7, with the reason recorded. Every other version is checked at the time of pinning through `/dependency`; the spec's figures are observations, not pins. The installed uv (0.13.3) and pnpm (12.26.0) differ from the spec's baseline (0.13.13, 12.27.0), and Node is 24.23.0 against a 26.14.0 target; tool pins are settled the same way.

**Import boundaries.** Backend: `core` imports no feature; a feature does not import another feature's internals. Web: `shared` imports neither `features` nor `app`; a feature imports no other feature and not `app`. import-linter and the web rule are named in `docs/process/sdlc.md` section 5 and in this roadmap slice; recorded through `/dependency` and listed at hand-over.

**Layout (ADR-0003).** Backend: `backend/src/n2watch/` with `core/` (settings, database) and one package per feature, starting with `health/`; tests in `backend/tests/` split into `unit/` and `integration/`. Frontend: `frontend/src/app/` (thin routes), `frontend/src/features/`, `frontend/src/shared/`.

## Steps

1. Branch `wi-001-walking-skeleton`. Pre-commit: pin pre-commit and gitleaks through `/dependency`, start `docs/dependency-baseline.md`, write `.pre-commit-config.yaml` and `.githooks/pre-commit`; prove the secret case of C9.
2. Draft the layout ADR; the owner accepts it.
3. Settle tool versions (uv, Node, pnpm) and the Python and PostgreSQL versions.
4. `backend/`: project, pins, Ruff and mypy configuration, settings module with its test (C7), `/health` with its integration tests through Testcontainers (C2, C3). Add Ruff to pre-commit.
5. Alembic and the baseline revision, with the upgrade and downgrade test (C4, integration part).
6. `frontend/`: project, pins, ESLint, Prettier and Vitest configuration, configuration module with its test (C7), the `/api` rewrite, placeholder page. Add Prettier to pre-commit.
7. Dockerfiles, `compose.yaml`, `.env.example`, `migrate` job; `make install`, `up`, `down` (C12).
8. `make check` and the separate targets; import-boundary contracts (C8); `make stack-test` (C1, C4, C5, C6).
9. The untested-criteria script (C13) and the CI workflow (C14, run locally step by step).
10. Prove the format-on-edit hook (C10), pre-commit's format case (C9) and the frozen installs (C11). Propose the `.claude/` changes. Update `CLAUDE.md`, the roadmap and this item. `/done-check`.

## Progress

2026-12-07: drafted, owner's choices recorded above, approved and started.

## Done checklist

- [ ] Every criterion has a passing test or a dated manual check
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: the placeholder page loads at phone and desktop widths (no design review; slice 4 owns the page)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change has a migration (only the empty baseline here: upgrade and downgrade from empty)
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups

- TLS and access from beyond this machine (a reverse proxy or the host's own): not on the roadmap yet; propose a slice when the owner needs LAN access.
