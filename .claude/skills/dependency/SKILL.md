---
name: dependency
description: Add, upgrade, pin or remove an NT2W dependency the way the specification requires, covering Python packages, npm packages, container images, tools and model weights, with a checked version, a licence note and an entry in the dependency baseline. Use this before running uv add, pnpm add, any install command or changing an image tag or model revision, when the user asks to add or bump a library, and when tempted to pull in a package to solve a small problem.
argument-hint: "[package, image or model, and what it is for]"
---

# Dependencies

Section 18 of the specification makes pinned, checked versions a release gate, and the project's settings ask for confirmation on every install command. The purpose is to keep the dependency list small, current and explainable: every entry is something that must be patched, audited and licensed for years.

Request: $ARGUMENTS

## 1. Is it needed?

- Is it already listed in spec section 18 or 18.1? Then it is expected. Several listed packages can be handled in one pass (for example everything the walking skeleton needs): check them together, install them together, and add their rows to the baseline together.
- If it is not listed, first try the standard library, a dependency already present, or a few lines of code. If it is still wanted, it is a new dependency: tell the owner what it is for, what the alternatives are and what it brings with it, and wait for a yes. A dependency that changes the stack (a new framework, queue, database, service) needs an ADR.

## 2. Check the facts today

Look these up at the primary source (PyPI, the npm registry, the project's releases page, the image registry). Versions in the spec are observations from its date, and versions from memory are unreliable.

- Latest **stable** version. No prereleases, release candidates or nightlies.
- Compatibility with the pinned Python or Node version and with the packages it must work with (for example a React pair, SQLAlchemy with Alembic and psycopg, Taskiq with taskiq-redis and the Redis client).
- Licence, and whether it restricts distribution (the spec flags Redis AGPLv3, FFmpeg builds and model weights).
- Whether it is maintained: recent releases, open security advisories.
- For speech and ML packages: follow the tested upstream combination and the transformers-native route of ADR-0001. Do not move the ML environment to the newest version without evidence that wheels exist for the target hardware.

## 3. Install with the project's tools only

- Python: uv, with an exact version, in the right environment: `backend/` for the application, `asr-env/` for the speech-model libraries of the transcription worker. Each has its own lockfile.
- JavaScript: pnpm, with an exact version. Node itself through fnm and `.node-version`.
- Never pip, Poetry, Conda, npm or yarn for project dependencies; mixed lockfiles are what section 18.2 rules out.
- Images: an exact tag and digest. Models: the exact revision hash.
- Commit the manifest and the lockfile together.

## 4. Record it

Add or update the row in `docs/dependency-baseline.md` (create the file on first use with these columns): component · version · where it is used · licence · source checked and date · compatibility evidence (which tests passed) · notes and known limits.

## 5. Prove nothing broke

Run the full check commands from `CLAUDE.md`. For an upgrade: one dependency per change, read its changelog for breaking changes, and say in the commit what was checked.

The tests fake every outside service, so they cannot notice that a new version of its client behaves differently. When the package is one an adapter is built on and `backend/tests/live/` has a check for that adapter, run it too and record the result in the baseline row. For yt-dlp: `cd backend && uv run python tests/live/youtube_history_walk.py` (one small channel, three requests).

## Removing

When a dependency is no longer imported, remove it from the manifest, the lockfile and the baseline in the same change.
