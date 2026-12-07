# Dependency baseline

Every package, image, tool and model N2Watch depends on directly, at the exact version in use, with where that version was checked. Spec section 18 makes this a release gate; the `/dependency` skill keeps it current. Transitive packages are pinned by the lockfiles and are not listed here.

## Tools

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| uv | 0.13.13 | Python environments and locks for every Python project | MIT or Apache-2.0 | github.com/astral-sh/uv releases, 2026-12-07 | `uv lock` and `uv sync --locked` in `tools/` | Same as spec §18. Updated on the developer machine from 0.13.3 with `uv self update 0.13.13` |
| CPython (tools) | 3.15.2 | `tools/` environment | PSF-2.0 | `uv python list`, 2026-12-07 | pre-commit 4.7.0 installs and runs | Same as the application target under OD-04 |
| pre-commit | 4.7.0 | `tools/`, run from `.githooks/pre-commit` | MIT | pypi.org/project/pre-commit, 2026-12-07 (released 2026-10-12) | Hooks run on the staged tree; WI-001 C9 | Requires Python ≥ 3.11. Owner chose the framework (WI-001) |
| pre-commit-hooks | v6.0.0 (commit 3e8a8703264a2f4a69428a0aa4dcb512790b2c8c) | `.pre-commit-config.yaml`: file hygiene hooks | MIT | github.com/pre-commit/pre-commit-hooks tags, 2026-12-07 | All hooks pass on the repository | Pinned to the commit, not the tag. Fetched from GitHub on first run |

## Python packages (backend)

Pinned exactly in `backend/pyproject.toml`; the whole tree in `backend/uv.lock`. Checked on pypi.org on 2026-12-07. Compatibility evidence for every row: `uv sync --locked` on CPython 3.15.2, and the backend's unit and integration tests, Ruff and mypy strict pass (WI-001).

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| CPython (backend) | 3.15.2 | `backend/.python-version`, backend image | PSF-2.0 | `uv python list`, 2026-12-07 | As above | OD-04 first choice; every dependency has 3.15 wheels or is pure Python, so the 3.14.10 fallback was not needed |
| fastapi | 0.165.2 | API | MIT | PyPI, 2026-12-07 (released 2026-12-05) | As above | Same as spec §18 |
| starlette | 1.10.0 (through fastapi) | API | BSD-3-Clause | PyPI, 2026-12-07 | As above | Transitive; listed because its test client decides the HTTP test package (httpx2) |
| uvicorn | 0.56.0 | API server in the backend image | BSD-3-Clause | PyPI, 2026-12-07 (released 2026-12-07) | As above | Plain install, without the `standard` extras |
| sqlalchemy[asyncio] | 2.1.10 | Database engine; async with greenlet | MIT | PyPI, 2026-12-07 | As above | Same as spec §18. The `asyncio` extra brings greenlet 3.5.6 (MIT and PSF-2.0), which has CPython 3.15 wheels |
| alembic | 1.20.1 | Migrations, the `migrate` job | MIT | PyPI, 2026-12-07 | Upgrade and downgrade test from empty | |
| psycopg[binary] | 3.3.9 | PostgreSQL driver, async for the API and sync for Alembic | LGPL-3.0-only | PyPI, 2026-12-07 | As above | The binary extra bundles libpq. LGPL: used unmodified as a library; note for the licence review (OD-25) |
| pydantic | 2.14.4 | HTTP schemas, settings | MIT | PyPI, 2026-12-07 | As above | Its mypy plugin is enabled |
| pydantic-settings | 2.16.4 | `core/settings.py` | MIT | PyPI, 2026-12-07 | As above | |
| httpx2 | 2.18.1 (dev) | Starlette's test client | BSD-3-Clause | PyPI, 2026-12-07 (released 2026-12-07) | As above | Spec §18.1 lists httpx. Starlette 1.10 deprecates httpx for its test client in favour of httpx2, so the tests use httpx2. Which client the backend uses for its own outgoing calls is settled when the first one is written |
| pytest | 9.2.0 (dev) | Tests | MIT | PyPI, 2026-12-07 | As above | |
| pytest-asyncio | 1.5.0 (dev) | Async tests | Apache-2.0 | PyPI, 2026-12-07 | As above | |
| testcontainers[postgres] | 4.15.0 (dev) | Real PostgreSQL for integration tests | Apache-2.0 | PyPI, 2026-12-07 (released 2026-07-24) | As above | Owner's choice (WI-001). Needs `DOCKER_HOST` for the current Docker context and `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock` for its clean-up container; the Makefile sets both |
| ruff | 0.17.6 (dev) | Format and lint | MIT | PyPI, 2026-12-07 | As above | Rule families from `docs/process/sdlc.md` section 5 |
| mypy | 2.4.1 (dev) | Strict type checking | MIT | PyPI, 2026-12-07 | As above | |
| import-linter | 2.17 (dev) | Import-boundary contracts | BSD-2-Clause | PyPI, 2026-12-07 | Contracts pass (WI-001 C8) | Named in `docs/process/sdlc.md` section 5 |

## Images

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| gitleaks | v8.30.1, `ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f` (index digest; amd64 and arm64) | Pre-commit secret scan on staged changes; CI later | MIT | github.com/gitleaks/gitleaks releases (published 2026-03-21) and `docker buildx imagetools inspect`, 2026-12-07 | Rejects a staged fake GitHub token; passes the clean tree (WI-001 C9) | Owner's choice (WI-001). Last release is March 2026; commits continue (latest 2026-10-23). Inside the container git must be told the mount is a safe directory, or gitleaks passes without scanning |
| postgres | 19.0-trixie, `postgres@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e` (index digest) | `postgres` service in `compose.yaml`; integration tests (read from `compose.yaml`) | PostgreSQL Licence | Docker Hub tags and `docker buildx imagetools inspect`, 2026-12-07 (tag updated 2026-11-26) | Integration tests and the migration test pass on it | OD-04 first choice (19.0). Debian trixie rather than Alpine, so that collation and text handling come from glibc |
