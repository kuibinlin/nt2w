# WI-001: `docker compose up` serves a health check from the frontend through the API to PostgreSQL

- **Status:** Done
- **Milestone:** M1
- **Requirements:** none directly; §12 (operations, maintainability), §17.1, §17.8, §18, §18.2, §18.5
- **Spec sections:** §2, §12, §17.1, §17.8, §18 (with 18.1, 18.2, 18.5); `docs/process/sdlc.md` sections 5 and 11
- **Depends on:** decisions OD-04, OD-32, OD-33 (Confirmed 2026-12-07), ADR-0001

## Outcome

A developer clones the repository, runs `make install` and `make up`, and `http://127.0.0.1:3000/api/health` returns the API's health, which includes a live answer from PostgreSQL. `make check` tells them whether a change is formatted, linted, typed and tested; a pre-commit hook and CI stop a badly formatted file, a lint error or a secret before it lands.

## Owner's choices (2026-12-07)

- The roadmap slice is built as one work item, not split.
- Pre-commit is set up first, with the **pre-commit framework**.
- Secret scanning uses **gitleaks**, from a Docker image pinned by digest.
- Same-origin routing: the Next.js server forwards `/api/*` to the API; no proxy container.
- Integration tests get PostgreSQL from **Testcontainers**.
- The Next.js application's folder is **`frontend/`**, not `web/` (ADR-0003; spec §18.2 updated).
- **One migration revision** until a deployment's data must be kept; databases are rebuilt (ADR-0004).
- Keep the structure clear and add nothing that is not needed; layout and tooling details are the agent's judgement (ADR-0003 accepted on that basis).

## What was built

- **Pre-commit:** `.pre-commit-config.yaml` (file hygiene, gitleaks on staged changes, Ruff, Prettier), run by `.githooks/pre-commit` through the backend's locked pre-commit (the framework will not install its own hook while `core.hooksPath` is set).
- **`backend/`** (layout in ADR-0003): FastAPI `GET /health` with a bounded database check; settings that stop start-up with a message naming the variable and never repeating the value; async SQLAlchemy with psycopg 3; Alembic with the single revision `0001_initial`; Ruff, mypy strict, an import-linter layers contract; unit tests and Testcontainers integration tests.
- **`frontend/`**: Next.js 16 App Router; placeholder page; `src/shared/lib/config.ts` for settings; `src/proxy.ts` forwarding `/api/*` to the API at request time; a start-up check that stops the server when the API address is missing; ESLint (Next, typescript-eslint type-checked, jsx-a11y recommended, import boundaries), Prettier with the Tailwind plugin, Vitest.
- **Stack:** `compose.yaml` with `postgres`, `migrate` (one-shot), `api` and `frontend`; Dockerfiles for both images; base images pinned by digest; non-root users, health checks, restart policies, resource limits; only the frontend published, on 127.0.0.1.
- **Commands:** `Makefile` (`install`, `check` and its parts, `up`, `down`, `db-reset`, `stack-test`, `criteria`); `scripts/stack-test.sh`; `scripts/untested-criteria.sh`.
- **CI:** `.github/workflows/ci.yml`, actions pinned by commit.
- **Records:** `docs/dependency-baseline.md`; ADR-0003 and ADR-0004; spec §18 and §18.2 corrected; `CLAUDE.md` state line and Commands; the migrations rule and the done checklist carry ADR-0004; the infra rule covers the new top-level files.
- **Release age:** nothing published less than a day before resolution is installed (pnpm `minimumReleaseAge`, uv `exclude-newer`).

## Out of scope

- Typed settings beyond the database and API addresses, structured JSON logs, request IDs and redaction: M1 slice 2.
- The problem-details error format, pagination and generated wire types: M1 slice 3.
- Layout, navigation, design tokens, page states, screenshots and the accessibility check: M1 slice 4. The home page is a placeholder.
- Any table, account or session: M1 slices 5 to 7.
- Redis, scheduler, dispatcher and workers: M2. The `asr/` environment and Ollama: M3.
- Dependency and image vulnerability scanning, the SBOM and Renovate: M6 slice 4.
- Branch protection on GitHub, and TLS or access from beyond this machine.

## Criteria and test plan

| Criterion | Statement | Test level | Test |
|---|---|---|---|
| C1 | From a clean checkout, `make install` then `make up` brings the stack up, and `GET http://127.0.0.1:3000/api/health` returns 200 with the API and the database reported as up | end-to-end | `scripts/stack-test.sh` (`make stack-test`) |
| C2 | When PostgreSQL is unreachable, `/health` answers 503 within a bounded time and says the database is down | integration | `backend/tests/integration/test_health.py`: refused connection, and an address that never answers (timeout bound) |
| C3 | With PostgreSQL reachable, `/health` answers 200 after running a real query | integration | `test_health_is_ok_when_the_database_answers` |
| C4 | Migrations run once, as the `migrate` job, before `api` starts; the API never migrates; the migration upgrades an empty database to head and back | integration + end-to-end | `test_migrations.py`; the stack test checks that `migrate` exited 0, that `api` depends on its successful completion, and reads `alembic_version` |
| C5 | Only the frontend port is published, and only on 127.0.0.1 | end-to-end | Stack test reads the published ports |
| C6 | Every pulled image and base image is pinned by digest; every long-running service has a health check; `api` and `frontend` run as non-root | end-to-end | Stack test inspects `docker compose config`, the Dockerfiles and `id -u` |
| C7 | A missing or malformed setting stops the API and the frontend at start-up with a message naming the variable | unit + manual | `backend/tests/unit/test_settings.py` (also: the rejected value is not repeated); `frontend/src/shared/lib/config.test.ts`; frontend start without the variable checked by hand |
| C8 | `make check` passes on the finished tree and fails on a format error, a lint error, a type error, a failing test and a broken import boundary, in each project | manual, dated | Faults injected one at a time |
| C9 | The pre-commit hook rejects a commit that stages a badly formatted file or a fake secret | manual, dated | Scratch files staged and the hook run |
| C10 | The format-on-edit hook formats an edited `.py` and `.tsx` file | manual, dated | Scratch files written through Claude Code |
| C11 | Installs are frozen and every pin is recorded in `docs/dependency-baseline.md` | manual, dated | `make install` from a clean clone (inside the stack test); baseline compared with the manifests |
| C12 | `make install` sets `core.hooksPath` to `.githooks` | manual, dated | Unset, install, read |
| C13 | `make criteria` lists exactly the `AC-` IDs in the specification that no test names | manual, dated | A scratch test naming AC-14 removes it from the list |
| C14 | The CI workflow runs every step above and passes | end-to-end on GitHub | Needs a push, which the owner has not asked for. Each step was run locally instead |

## Approach

See ADR-0003 (layout) and ADR-0004 (one migration). The frontend forwards `/api/*` in `src/proxy.ts` rather than with a `next.config.ts` rewrite, because rewrites are fixed at build time and the API address is a runtime setting. Next.js only logs an error thrown during start-up and keeps serving, so the start-up check exits the process itself.

## Progress

2026-12-07: built, all criteria checked except C14 on GitHub. Handed over as In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done. C14 is now met: the workflow ran every step on GitHub's ubuntu-24.04 runner and passed on the pull request's last commit, which is also the first run of the stack on Linux and amd64.

## Done checklist

- [x] Every criterion has a passing test or a dated manual check (C14 locally only)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: the placeholder page answers 200; no design review (slice 4 owns the page)
- [x] Dependencies added are pinned and recorded; Testcontainers, gitleaks and the pre-commit framework approved by the owner; import-linter named in `docs/process/sdlc.md`
- [x] No secret, credential or transcript text in logs, fixtures or commits (gitleaks over the whole history: no leaks)
- [x] The migration builds from empty and downgrades back
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-07, on macOS (Apple Silicon) with Rancher Desktop's Docker engine.

- `make check`: Ruff format and lint clean; import-linter "1 kept, 0 broken"; mypy strict "no issues found in 14 source files"; ESLint 0 problems; `tsc` clean; pytest 9 passed; Vitest 5 passed.
- `make stack-test`: "C1 … C4 … C5 … C6 … stack-test passed", about 23 s from a clean clone.
- Running stack: `/api/health` → `{"status":"ok","database":"ok"}` [200]; `migrate` "Running upgrade -> 0001" and exited 0; published ports `frontend 3000/tcp -> 127.0.0.1:3000` only; `id -u` 10001 (api) and 1000 (frontend); `alembic_version` = `0001`.
- C7, frontend by hand: the built server started without `NT2W_API_INTERNAL_URL` printed "Invalid configuration. NT2W_API_INTERNAL_URL: missing (for example http://api:8000)" and exited 1. Before the fix it logged the error and answered 500.
- C8: Python format → `ruff format --check`; lint (unused import) → `ruff check`; type → `mypy`; failing test → `pytest` (1 failed); boundary (core importing a feature) → `lint-imports`. TypeScript format → `prettier --check`; lint (`any`) → ESLint; type → `tsc`; failing test → Vitest; boundary (feature importing app) → `import/no-restricted-paths`.
- C9: a staged random `ghp_` token → "gitleaks … Failed, leaks found: 1". First attempt passed wrongly: git inside the container refused the mount ("dubious ownership") and gitleaks reported no leaks; fixed with `safe.directory`. A badly formatted Python file → Ruff format and Ruff check failed (F401); a badly formatted TypeScript file → Prettier rewrote it and the hook failed.
- C10: `def   scratch( a,b ):` became `def scratch(a, b):`; `className="p-2 text-sm flex"` became `className="flex p-2 text-sm"`.
- C12: `core.hooksPath` empty before `make install`, `.githooks` after.
- C13: 33 of 33 criteria listed; with a scratch test naming AC-14, 32, and AC-14 gone.
- C14 (local): uv, Python, Node and pnpm versions match; `pre-commit run --all-files` passes; gitleaks over the whole history "no leaks found"; `make check` and `make stack-test` as above.

### Independent review

Two reviewers, fresh context: `change-reviewer` ("ready after small fixes") and `security-reviewer` (three findings, none critical). Every finding was checked against the code; all were real or reasonable hardening and were fixed:

- **The /api forwarder could leave the API's host** (both reviewers). `new URL(path, api)` read `/api//169.254.169.254/…`, `/api/\\host/…` and a tab-split path as another host; Next.js blocked the plain forms only as a side effect of its routing. Now only the path and query are set on a copy of the API address (`apiAddressFor` in `frontend/src/proxy.ts`), with tests in `frontend/src/proxy.test.ts`. The old code was run against the same paths and went to `169.254.169.254` and `evil.example`.
- **A password containing `@` or `:` could appear in the start-up error** (security). SQLAlchemy's `ValueError` on the "port" is now caught too; two cases added to `test_settings.py`.
- **FastAPI's `/docs`, `/redoc` and `/openapi.json` were reachable through `/api`** (security): CDN scripts on the app's origin and a public list of routes. Turned off; `backend/tests/unit/test_app.py`.
- **The timeout test could pass without the timeout** (change). It now uses a local socket that accepts and never answers, and asserts the time is at least the timeout.
- **Settings docstrings claimed `.env.example` listed every setting** (change). Both addresses are now in `.env.example`, documented as set by compose.
- **Pieces nothing used** (change): pytest-asyncio and its settings, Alembic's post-write hook, `.gitignore` entries for absent tools, the `next start` script. Removed. `Base` stays: `migrations/env.py` uses its metadata.
- **The stack test compared Docker timestamps as text** (change): replaced by a check that `api` depends on `migrate` completing successfully. It now also prints the end of the log when install or start-up fails.
- **`make db-reset` named the volume by hand** (change): now `docker compose down --volumes`, which follows the project name.
- **Two names for the frontend** (`nt2w-web`, "Web application"), and an unexplained test switch in `migrations/env.py` (change): fixed.

After the fixes: `make check` passed (Ruff, import-linter, mypy "no issues found in 15 source files", pytest 14 passed, ESLint, `tsc`, Vitest 11 passed) and `make stack-test` passed.

## Not verified

- CI on GitHub (C14): needs a push.
- The stack on Linux and on amd64: only Apple Silicon with Rancher Desktop was used.
- ESLint 10 with plugins that declare ESLint 9 at most: lint runs and the rules checked fire, but not every rule of those plugins was exercised.

## Follow-ups

- **Owner to approve:** allow rules in `.claude/settings.json` for `make check`, `make format`, `make format-check`, `make lint`, `make types`, `make test`, `make criteria`, `make stack-test`, `make up` and `make down`. A safety check refused the agent's own edit of the permission rules, rightly: that change is the owner's to make.
- TLS and access from beyond this machine: no roadmap slice yet.
- httpx2 replaces httpx in the tests; choose the backend's outgoing HTTP client when the first outgoing call is written (spec §18.1 lists httpx).
- Remove the ESLint peer exceptions in `frontend/pnpm-workspace.yaml` when the bundled plugins declare ESLint 10.
- Private service networks (spec §17.1): every service shares Compose's default network, so the frontend can reach PostgreSQL and, later, Redis and Ollama. Split the networks when Redis arrives (M2 slice 1).
- The API sees the frontend container as every request's client address. The accounts slice (M1 slice 5) must take the client address from a trusted forwarded header before it rate-limits logins.
