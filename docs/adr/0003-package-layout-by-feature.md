# ADR-0003: The repository is laid out by feature, with a small shared core

- **Status:** Accepted
- **Date:** 2026-12-07
- **Decided by:** owner (delegated to the agent's judgement in the WI-001 session)
- **Closes:** none (OD-33, "by feature, with thin routes", was Confirmed on 2026-12-07; this records the folders)
- **Spec sections affected:** §12 (maintainability), §18.2

## Context

OD-33 settled the principle: code is organised by feature in both the backend and the web application, and routes are thin. Spec section 18.2 gives only the top level (`backend/`, `asr/`, `web/`, `infra/`); the owner asked during WI-001 for the Next.js application's folder to be called `frontend/`, so that the two halves are named for what they are. The walking skeleton (WI-001) creates the first folders, and every later slice puts its code beside them, so the exact places are fixed once here. The area rules in `.claude/rules/` are matched to these paths.

## Options considered

| Option | For | Against |
|---|---|---|
| By feature, with a shared core (chosen) | What changes together lives together; a slice touches one folder per side; matches OD-33 and the project's rules | A newcomer must learn where shared code stops and a feature starts |
| By layer (`routers/`, `models/`, `services/`; `components/`, `hooks/`) | Familiar from framework tutorials | One feature spreads over every folder; ruled out by OD-33 |
| `web/` for the Next.js application, as spec §18.2 shows | Matches the specification's sketch | "Web" does not say which half of the system it is; the owner chose `frontend/` |
| Backend package at `backend/nt2w/` (flat) | One folder less | Tests can import the source tree by accident instead of the installed package; `src/` is uv's default for an application with a package |

## Decision

```text
nt2w/
  backend/                    FastAPI, and later the scheduler, dispatcher and workers
    src/nt2w/
      main.py                 builds the FastAPI app and includes each feature's router
      core/                   settings, database session; later security and logging
      <feature>/              e.g. health/, accounts/, channels/, search/
        routes.py             thin HTTP edge
        schemas.py            request and response models
        tables.py             SQLAlchemy tables
        service.py            the rules, including authorisation
    migrations/               Alembic environment and revisions
    tests/
      unit/                   pure logic, no database
      integration/            real PostgreSQL (Testcontainers)
  asr-env/                    separate transcription environment (ADR-0001), from M3; named asr/ until 2026-12-12
  frontend/
    src/app/                  Next.js routes: thin, compose features
    src/features/<feature>/   components, hooks, API calls and types of one feature
    src/shared/ui/            shadcn/ui components and other product-agnostic pieces
    src/shared/lib/           configuration and other shared code
  scripts/                    the few shell scripts that make and CI run (stack test, criteria report)
  compose.yaml, Makefile, .env.example
```

A feature has only the files it needs: `health/` has a `routes.py` and nothing else. Imports point one way, enforced in `make check`: in the backend, `core` imports no feature, and a feature does not import another feature's modules other than its `service.py`; in the frontend, `shared` imports neither `features` nor `app`, and a feature does not import another feature.

## Consequences

- A slice adds one folder in `backend/src/nt2w/` and one in `frontend/src/features/`, plus routes under `frontend/src/app/`.
- shadcn/ui is configured to write its components to `src/shared/ui/` rather than its default `components/ui/`.
- `.claude/rules/` path patterns are checked against this layout in WI-001.
- Repository-wide developer tools (pre-commit) are development dependencies of the backend, not a project of their own.
- Ruled out: folders by technical layer, barrel files that re-export a feature, a `utils` package, and placeholder folders or files kept only to show where code will go.

## How we will know it was wrong

A change regularly touches three or more features at once, or the import contracts need exceptions to let ordinary work through: then a feature boundary is in the wrong place.

## Amendment (2026-12-08, WI-013; under the owner's delegation, confirmed by the owner on 2026-12-11)

Pure logic that several features build on has a layer of its own, below the features and above `accounts` and `core`. The first is `transcription` (chunking, reconciliation, segment building, the joining rule): transcript storage (`videos`) needs its segment type, its order check and its joining rule now, and the transcription worker and search (FR-12) will need them later. Such a package imports nothing from the database, the web or the queue, which its purity test checks, so features may import any of its modules. The rule above, that a feature imports no other feature's modules but its `service.py`, still holds between features. Code that touches the database or a model, such as the transcription worker of M3 slice 4, is a feature, not part of `transcription`.

## Amendment (2026-12-12; the owner's decision)

The transcription environment's folder is `asr-env/`, not `asr/`. It holds an environment and no code: a `pyproject.toml`, its lockfile and the Python version. The code that needs it is the backend package `backend/src/nt2w/asr/`, so two folders called `asr` read as one, and the top-level one was named for code it does not hold. The folder was renamed before the first release, while no deployment depends on its path.

With it, the build context that passes the folder to the Dockerfile is named `asr-env` (it was `asr-project`). Nothing else is renamed: the backend package `asr`, the project name `nt2w-asr` in the lockfile, the Dockerfile's `asr` stage and the Compose profile `asr` keep their names. The profile stays because an operator's `.env` names it, and Compose ignores a profile it does not know without an error: after a rename, an old `.env` would stop starting the transcription worker and say nothing. The lockfile is unchanged, byte for byte.

Documents written before this date (earlier ADRs, the open-decisions register and work items) say `asr/` for this folder and are left as they were written.
