# WI-031: An operator can install NT2W from its documents, and a release says what it is made of and under which licences

- **Status:** In progress
- **Milestone:** M6 (roadmap M6, slice 7)
- **Requirements:** §12 (security: TLS and access controls beyond localhost; operations: documented processes), §16 (licence and dependency audit before public release), §18.5 (version manifest, SBOMs, third-party notices, licence review)
- **Spec sections:** §12, §16, §18, §18.4, §18.5
- **Depends on:** ADR-0022 (NT2W is AGPL-3.0-only; closes OD-25 for NT2W's own licence) · WI-026 (alerts, metrics token) · WI-027 (backup) · WI-028 (`make sbom`) · WI-029 (limits, trusted proxies)

## Outcome

A new operator follows `docs/operations/setup.md` from a clean host to a running instance, reachable over HTTPS behind their own reverse proxy, monitored and backed up. A release carries a version manifest generated from the pins, third-party notices generated from the lockfiles and installed packages, and a licence review that names what needs the owner's attention before NT2W is distributed.

## In scope

- `docs/operations/setup.md`: prerequisites, clone, `make install`, settings (pointing to `.env.example`), profiles and the native Mac workers, first administrator, public address, reverse proxy with TLS and `NT2W_TRUSTED_PROXY_HOPS`, metrics token and Prometheus, alerts and `NT2W_ALERT_DISK_PATH`, host monitoring, backups, upgrades, logs.
- `scripts/version-manifest.sh` (`make version-manifest`) writing `docs/release/version-manifest.md`, and a host record into `.local/`.
- `scripts/third-party-notices.sh` (`make third-party-notices`) writing `THIRD_PARTY_NOTICES.md`.
- `docs/release/licence-review.md`.
- `README.md` at the root.
- `docs/dependency-baseline.md`: the licences checked here (FFmpeg's Debian build, the Qwen weights).

## Out of scope

- Editing `CLAUDE.md` (another agent edits its Commands section; the coordinator adds the new targets) and `.claude/` (not allowed).
- The specification and the roadmap: edits are listed under Follow-ups.
- Pinning the model revisions or the FFmpeg package version: a `/dependency` change with its own evidence (Follow-ups).
- Publishing images or a release; a contributor licence agreement (ADR-0022's consequence).
- Legal advice: the review states what was checked and what was not.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The setup guide covers the operator's path from a clean host, and every `make` target and `NT2W_` setting it names exists | unit; manual reading | `test_release_documents.py` reads the guide: each `make <target>` is a target of the `Makefile`, each `scripts/…` exists, each `NT2W_…` is in `.env.example`; the guide was read against the scope list |
| C2 | The version manifest is generated from the files that pin each version (interpreters, tools, image references with digests, model settings, direct packages, lockfile hashes), the committed file is current, and the CPU architecture is recorded per host | unit | `scripts/version-manifest.sh --check` passes on the committed file and fails, naming the fix, on a stale one; the host record was written and read |
| C3 | The third-party notices list every package of the three lockfiles with the licence its installed metadata declares, the stack's images and the model weights; packages for other platforms are listed as such | manual (regenerated at release) | Run on this machine with both Python environments and `node_modules` installed; the package counts compared with the lockfiles |
| C4 | The licence review names each item that needs attention for distribution under AGPL-3.0 (Redis, FFmpeg's build, yt-dlp and its GPL dependency, psycopg, sharp's libvips, the weights, the summary model, Grafana), says what was verified and how, and says that it is not legal advice | manual | Facts checked in this session: FFmpeg's configuration in a container of the pinned base; the SBOMs of `make sbom`; the Hugging Face and Ollama registries' licence metadata |
| C5 | `README.md` says what NT2W is, its licence, and where to start | manual | Read |

## Approach

- **Generated, not typed.** Both generators are POSIX shell with `awk` and `jq`, like the repository's other scripts; `jq` is already a prerequisite. No new tool.
- **The manifest is the same on every machine.** It holds only what the repository pins, so a unit test can compare it (like `make api-types`). What depends on the host (CPU architecture, Docker's versions, the image IDs built there) is written to `.local/version-manifest-host.md`, to be kept with the deployment's notes.
- **Licences from installed metadata.** Python: each `*.dist-info/METADATA` of `backend/.venv` and `asr/.venv` (the SPDX expression, else the short licence field, else the classifiers, else the first line of the licence file). Frontend: `pnpm licenses list`. Images and weights: the baseline's rows, so that a licence is typed in one place only. Not checked in CI: `asr/.venv` is not installed there; regenerated at release.
- **Distribution is the line.** The review separates what the repository distributes (source only), what an operator builds (images, from the Dockerfiles), and what would change if images were published.

## Steps

1. Work item.
2. Version manifest, its make target and its test.
3. Third-party notices and its make target; baseline rows for FFmpeg and the weights.
4. Licence review.
5. Setup guide and its test.
6. README.
7. Merge `part-two`, regenerate, checks, review.

## Progress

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
