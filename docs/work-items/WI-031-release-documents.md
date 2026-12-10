# WI-031: An operator can install NT2W from its documents, and a release says what it is made of and under which licences

- **Status:** Done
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
| C2 | The version manifest is generated from the files that pin each version (interpreters, tools, image references with digests, model settings, direct packages, lockfile hashes), the committed file is current, and the CPU architecture and GPU runtime are recorded per host | unit | `scripts/version-manifest.sh --check` passes on the committed file and fails, naming the fix, on a stale one; the host record was written and read |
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

2026-12-10: all steps done; in review. Choices made along the way, under the owner's delegation:

- **The notices live at the root** as `THIRD_PARTY_NOTICES.md`, where people look for them; the review and the manifest in `docs/release/`.
- **The manifest's test runs in `make test`** (a unit test, like the API types' check in `make check`). The cost: a change to a lockfile, an image, an interpreter or a model setting fails the check until `make version-manifest` is run and committed; the message says so.
- **The notices are not checked in CI**: they need `asr/.venv`, which CI does not install. They are regenerated at release (`docs/release/licence-review.md`, "At each release").
- **Licences of images and weights are read from `docs/dependency-baseline.md`**, so that each is typed in one place. The baseline's FFmpeg and Qwen rows were updated with what was checked here.
- **The asr environment was installed in this worktree** (`cd asr && uv sync --locked`, inside the project, from uv's cache) to read its packages' metadata.
- `CLAUDE.md` was not edited, at the coordinator's request: the new targets are `make version-manifest` and `make third-party-notices`.

Surprises: the frontend image carries sharp's prebuilt libvips (LGPL-3.0-or-later), which NT2W does not use; Debian's FFmpeg is the GPL build; `pnpm-lock.yaml` holds two documents, the first locking pnpm itself.

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check): C1 and C2 by unit tests; C3, C4 and C5 by the dated checks under Evidence
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`): change review, finding by finding below
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking: none added
- [x] No secret, credential or transcript text in logs, fixtures or commits: no `.env` was read; the generated files hold versions, hashes and licences only
- [x] Specification, ADRs, open decisions and code agree: no disagreement found; the spec's pointers to the new documents are a Follow-up
- [x] Independent review done; findings handled (change reviewer)
- [x] What was not verified is stated (below, and in `docs/release/licence-review.md`)

## Evidence

All on 2026-12-10, on the developer's Mac (arm64, Docker 29.9.2).

- `make install`: passed; created this worktree's `.env` (not read).
- `cd asr && uv sync --locked`: installed from uv's cache.
- `make version-manifest`: wrote the manifest and `.local/version-manifest-host.md` (arm64, Darwin, Docker Engine and Compose versions, runtimes `runc`, GPU "Apple M4 Max", the nt2w images' IDs). `scripts/version-manifest.sh --check`: exit 0 on the committed file.
- `pytest tests/unit/test_release_documents.py`: 4 passed. Faults: a manifest with one extra line fails the check with "run make version-manifest" (the test's own case); with ``make nope``, `NT2W_NOT_A_SETTING` and `docs/missing.md` appended to the guide, both C1 tests failed naming `nope` and `NT2W_NOT_A_SETTING`; the guide was restored.
- C3, `make third-party-notices`: 61 backend runtime and 32 development packages (`backend/uv.lock`: 94 less the project); 28 added by the transcription image (`asr/uv.lock`: 91 less two projects, 61 shared); frontend 150 runtime, 512 development and 115 for other platforms or pnpm itself (`pnpm-lock.yaml`: 777 keys). Six Python packages pinned for other platforms only (Windows, PyPy, Emscripten) are listed without a licence.
- C4, outside facts:
  - FFmpeg: in a throwaway container of `python:3.15.2-slim-trixie@sha256:08a4c22c…`, `apt-get install --no-install-recommends ffmpeg` gave `7:7.1.6-0+deb13u1`; `ffmpeg -version` shows `--enable-gpl` and no `--enable-nonfree`; `ffmpeg -L` prints the GPL version 2 or later.
  - `make sbom`: passed; four CycloneDX files. Debian packages: backend 88, frontend 80, postgres 148, redis 78 (Debian 13.8). The frontend image holds 17 npm packages, among them `@img/sharp-libvips-linux-arm64` 1.3.5 (LGPL-3.0-or-later), and not caniuse-lite.
  - Hugging Face API, `cardData.license`: `apache-2.0` for `Qwen/Qwen3-ASR-0.6B-hf`, `-1.7B-hf`, `Qwen3-ForcedAligner-0.6B-hf` (and the non-`-hf` repositories); none gated.
  - Ollama registry, `qwen3:4b-instruct`: its licence layer is the Apache License 2.0.
- Change review (change-reviewer): ready after small fixes. Handled in 3fdc03f:
  1. BSD `sed` read `[ \t]` as a backslash and `t`: now `[[:blank:]]`. Today's output was not affected.
  2. The guide suggested `-1.7B-hf` as a model setting, which the setting refuses: corrected.
  3. Spec §18.5 asks for the GPU runtime: the host record now has Docker's runtimes and the GPU.
  4. "About 3.5 GB" for the models now cites its source (`scripts/transcription-worker-native.sh`).
  5. The stale-manifest test no longer depends on Next.js's version.
  6. "Every service restarts" corrected to every long-running one (`migrate` does not).
  7. pnpm's pin in `frontend/Dockerfile` is in the manifest too.
  8. The guide says that `make version-manifest` also rewrites the tracked manifest, unchanged unless a pinned file changed.
  Both scripts now set `LC_ALL=C`, so that sorting cannot differ between macOS and CI.
- `git merge part-two` (WI-029's ADR-0024, spec and CLAUDE.md updates): no conflict; the manifest still current; the guide names ADR-0024.
- `make check` after the last change but this note (after the merge and the review fixes): exit 0; format, lint, import boundaries, the `asr/` lock check, mypy and tsc passed; backend 1625 passed, frontend 239 passed; the API types current. (Before the review fixes it had also passed, with the same counts.)

**Not verified:**

- The setup guide was not followed end to end on a clean host, and no reverse proxy, Prometheus scrape or outside health check was run: the Caddy and Prometheus snippets follow those tools' documented configuration. Reading `/api/metrics` with the bearer token through the frontend's proxy was not tried; the API side is WI-026's test.
- The compose file the guide suggests for watching another disk (`compose.disk.yaml`) was not run.
- The transcription image was not built; its licences rest on the FFmpeg container check and `asr/.venv` on macOS.
- `make stack-test` was not run (not asked; another agent owns it).
- Everything ran on arm64 only.

## Follow-ups

- **Owner's decisions before a public release** (`docs/release/licence-review.md`):
  - ~~confirm ADR-0022 (AGPL-3.0-only)~~ confirmed by the owner on 2026-12-10; decide on a contributor licence agreement before outside contributions;
  - whether NT2W will ever publish images: if so, each image's copyleft components (Debian's GPL packages, FFmpeg's GPL build, sharp's LGPL libvips, psycopg's LGPL) need their licence texts and a source offer;
  - the review of YouTube's terms and content rights that spec §12 and §16 ask for: not a licence question, and not done.
- **Pin the model revisions** (spec §18.4): a tested commit of `Qwen/Qwen3-ASR-0.6B-hf`, `-1.7B-hf` and `Qwen/Qwen3-ForcedAligner-0.6B-hf` in the dependency baseline, through `/dependency`. Today each operator chooses one. The newest commits on 2026-12-10 were `7f1569a4…`, `bcd2b5b7…` and `c07281df…` (Hugging Face API); not tested here.
- **A link to the source in the interface** (AGPL §13): the footer or an About text pointing to the repository, so that a modified instance's users see the offer. A UI change, so a fix with a screenshot.
- **sharp in the frontend image**: NT2W does not use `next/image`, yet the image carries sharp and its LGPL libvips. Leaving it out of the standalone output would remove a binary and a licence question.
- **An install path for operators without development tools**: `make install` installs uv's and pnpm's development environments; an operator needs only Docker, `.env` and the Makefile's Compose commands.
- **`CLAUDE.md`**: the Commands section can list `make version-manifest` and `make third-party-notices` (the coordinator edits it). The `/dependency` skill could say "regenerate the manifest after a lockfile or image change" (`.claude/` is the owner's).
- **Specification** (`/spec-change`, not made here): §18.5 can point to `docs/release/version-manifest.md`, `THIRD_PARTY_NOTICES.md` and `docs/release/licence-review.md`; §16's licence bullet can say the review is written and what stays open.
- The SBOMs name each image by its saved file (`/inputs/backend.tar`, WI-028's follow-up); the review read them by image name.
- FFmpeg's Debian package is not pinned to a version: Debian drops superseded versions from its mirror, so a pin would break builds. The version is read again at each release.
- taskiq-dependencies declares no licence; its licence file begins "MIT License". Confirm by reading it once, or ask upstream to declare it.
