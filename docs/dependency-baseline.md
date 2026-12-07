# Dependency baseline

Every package, image, tool and model N2Watch depends on directly, at the exact version in use, with where that version was checked. Spec section 18 makes this a release gate; the `/dependency` skill keeps it current. Transitive packages are pinned by the lockfiles and are not listed here.

## Tools

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| uv | 0.13.13 | Python environments and locks for every Python project | MIT or Apache-2.0 | github.com/astral-sh/uv releases, 2026-12-07 | `uv lock` and `uv sync --locked` in `tools/` | Same as spec §18. Updated on the developer machine from 0.13.3 with `uv self update 0.13.13` |
| CPython (tools) | 3.15.2 | `tools/` environment | PSF-2.0 | `uv python list`, 2026-12-07 | pre-commit 4.7.0 installs and runs | Same as the application target under OD-04 |
| pre-commit | 4.7.0 | `tools/`, run from `.githooks/pre-commit` | MIT | pypi.org/project/pre-commit, 2026-12-07 (released 2026-10-12) | Hooks run on the staged tree; WI-001 C9 | Requires Python ≥ 3.11. Owner chose the framework (WI-001) |
| pre-commit-hooks | v6.0.0 (commit 3e8a8703264a2f4a69428a0aa4dcb512790b2c8c) | `.pre-commit-config.yaml`: file hygiene hooks | MIT | github.com/pre-commit/pre-commit-hooks tags, 2026-12-07 | All hooks pass on the repository | Pinned to the commit, not the tag. Fetched from GitHub on first run |

## Images

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| gitleaks | v8.30.1, `ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f` (index digest; amd64 and arm64) | Pre-commit secret scan on staged changes; CI later | MIT | github.com/gitleaks/gitleaks releases (published 2026-03-21) and `docker buildx imagetools inspect`, 2026-12-07 | Rejects a staged fake GitHub token; passes the clean tree (WI-001 C9) | Owner's choice (WI-001). Last release is March 2026; commits continue (latest 2026-10-23). Inside the container git must be told the mount is a safe directory, or gitleaks passes without scanning |
