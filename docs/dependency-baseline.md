# Dependency baseline

Every package, image, tool and model N2Watch depends on directly, at the exact version in use, with where that version was checked. Spec section 18 makes this a release gate; the `/dependency` skill keeps it current. Transitive packages are pinned by the lockfiles and are not listed here.

**Release age.** Nothing published less than a day before resolution is installed: pnpm's `minimumReleaseAge: 1440` in `frontend/pnpm-workspace.yaml`, and uv's `exclude-newer = "1 day"` in `backend/pyproject.toml`. A compromised release is usually caught within hours. Where the newest release was too young, the one before it is pinned and the row says so.

## Tools

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| uv | 0.13.13 | Python environment and lock of the backend; `COPY --from` in the backend image | MIT or Apache-2.0 | github.com/astral-sh/uv releases, 2026-12-07 | `uv lock` and `uv sync --locked` in `backend/`; image builds | Same as spec §18. Updated on the developer machine from 0.13.3 with `uv self update 0.13.13` |
| pre-commit | 4.7.0 | Backend development dependency, run from `.githooks/pre-commit` | MIT | pypi.org/project/pre-commit, 2026-12-07 (released 2026-10-12) | Hooks run on the staged tree; WI-001 C9 | Requires Python ≥ 3.11. Owner chose the framework (WI-001) |
| pre-commit-hooks | v6.0.0 (commit 3e8a8703264a2f4a69428a0aa4dcb512790b2c8c) | `.pre-commit-config.yaml`: file hygiene hooks | MIT | github.com/pre-commit/pre-commit-hooks tags, 2026-12-07 | All hooks pass on the repository | Pinned to the commit, not the tag. Fetched from GitHub on first run |

## Python packages (backend)

Pinned exactly in `backend/pyproject.toml`; the whole tree in `backend/uv.lock`. Checked on pypi.org on 2026-12-07. Compatibility evidence for every row: `uv sync --locked` on CPython 3.15.2, and the backend's unit and integration tests, Ruff and mypy strict pass (WI-001).

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| CPython (backend) | 3.15.2 | `backend/.python-version`, backend image | PSF-2.0 | `uv python list`, 2026-12-07 | As above | OD-04 first choice; every dependency has 3.15 wheels or is pure Python, so the 3.14.10 fallback was not needed |
| fastapi | 0.165.2 | API | MIT | PyPI, 2026-12-07 (released 2026-12-05) | As above | Same as spec §18 |
| starlette | 1.10.0 (through fastapi) | API | BSD-3-Clause | PyPI, 2026-12-07 | As above | Transitive; listed because its test client decides the HTTP test package (httpx2) |
| uvicorn | 0.55.0 | API server in the backend image | BSD-3-Clause | PyPI, 2026-12-07 (released 2026-11-28) | As above | Plain install, without the `standard` extras. 0.56.0 was published on the day of checking (release age) |
| sqlalchemy[asyncio] | 2.1.10 | Database engine; async with greenlet | MIT | PyPI, 2026-12-07 | As above | Same as spec §18. The `asyncio` extra brings greenlet 3.5.6 (MIT and PSF-2.0), which has CPython 3.15 wheels |
| alembic | 1.20.1 | Migrations, the `migrate` job | MIT | PyPI, 2026-12-07 | Upgrade and downgrade test from empty | |
| psycopg[binary] | 3.3.9 | PostgreSQL driver, async for the API and sync for Alembic | LGPL-3.0-only | PyPI, 2026-12-07 | As above | The binary extra bundles libpq. LGPL: used unmodified as a library; note for the licence review (OD-25) |
| structlog | 26.1.0 | Structured logs (`core/logging.py`) | MIT or Apache-2.0 | PyPI, 2026-12-07 (released 2026-06-06) | Logging unit tests and the running stack (WI-002) | Spec §17.8 and §18.1 |
| taskiq | 0.13.0 | Job worker: Taskiq's `Receiver` runs the job task (`jobs/worker.py`) | MIT | PyPI, 2026-12-08 (released 2026-09-26; latest stable) | Queue gate tests in `tests/integration/jobs/` (WI-008) | OD-05. Brings aiohttp 3.14.5 (Apache-2.0 AND MIT), pycron 3.3.0 (MIT) and taskiq-dependencies 1.5.7 (licence not declared on PyPI; note for OD-25). Acknowledges a message even when the task raised: the job's state in PostgreSQL, not the acknowledgement, decides what runs again |
| taskiq-redis | 1.2.4 | `RedisStreamBroker`: Redis Streams with a consumer group (`jobs/broker.py`) | MIT | PyPI, 2026-12-08 (released 2026-09-28; latest stable) | As above | OD-05. Needs `redis>=8,<9`. Two defaults changed, both found by the gate tests (ADR-0005): the consumer group is created at `0`, not `$`; the worker restarts its receiver after Redis drops the group. Pending messages are reclaimed (`XAUTOCLAIM`) only after a read that returned new messages; recovery does not depend on it |
| redis | 8.2.0 | Redis client under taskiq-redis; the worker's liveness ping | MIT | PyPI, 2026-12-08 (released 2026-11-23; 8.2.1 is a beta) | As above | Spec §18.1: the version taskiq-redis declares |
| pwdlib[argon2] | 0.4.2 | Argon2id password hashes (`accounts/passwords.py`) | MIT | PyPI, 2026-12-08 (released 2026-11-15) | Account tests (WI-006) | Spec §17.2 and §18.1. Brings argon2-cffi 25.1.0 (MIT) and argon2-cffi-bindings 26.2.0, which has abi3 wheels for CPython 3.15 on macOS arm64 and Linux, so the image needs no compiler |
| cryptography | 51.0.1 | Encrypting notification credentials at rest with Fernet (`notifications/credentials.py`, WI-016) | Apache-2.0 OR BSD-3-Clause | PyPI, 2026-12-08 (released 2026-12-04) | `uv sync --locked` on CPython 3.15.2; WI-016 credential tests (encrypt, decrypt, wrong key) | Spec §18.1 lists it for encrypted notification credentials. abi3 wheels (`cp311-abi3`) for macOS arm64 and Linux; its cffi and pycparser were already in the lock through argon2-cffi-bindings. Apprise was not added (ADR-0012) |
| pydantic | 2.14.4 | HTTP schemas, settings | MIT | PyPI, 2026-12-07 | As above | Its mypy plugin is enabled |
| pydantic-settings | 2.16.4 | `core/settings.py` | MIT | PyPI, 2026-12-07 | As above | |
| httpx2 | 2.18.0 | Starlette's test client; since WI-012 also the summary stage's calls to the OpenAI-compatible model API (`summaries/openai_compatible.py`) | BSD-3-Clause | PyPI, 2026-12-07 (released 2026-12-04; 2.18.1 was too young) | As above; WI-012 adapter tests with `httpx2.MockTransport` | Spec §18.1 lists httpx. Starlette 1.10 deprecates httpx for its test client in favour of httpx2, so the tests use httpx2. Moved from the development to the runtime dependencies in WI-012 rather than adding the openai SDK (ADR-0006); same version, no new package in the lock |
| pytest | 9.2.0 (dev) | Tests | MIT | PyPI, 2026-12-07 | As above | |
| pytest-asyncio | 1.5.0 (dev) | Async tests (`asyncio_mode = "auto"`) | Apache-2.0 | PyPI, 2026-12-07; installed 2026-12-08 (released 2026-11-12; 2.0.0a1 is a prerelease) | Queue tests (WI-008) | Listed here since WI-001 but first installed by WI-008 |
| testcontainers[postgres,redis] | 4.15.0 (dev) | Real PostgreSQL and Redis for integration tests | Apache-2.0 | PyPI, 2026-12-07 (released 2026-07-24) | As above | Owner's choice (WI-001). Needs `DOCKER_HOST` for the current Docker context and `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock` for its clean-up container; the Makefile sets both |
| ruff | 0.17.6 (dev) | Format and lint | MIT | PyPI, 2026-12-07 | As above | Rule families from `docs/process/sdlc.md` section 5 |
| mypy | 2.4.1 (dev) | Strict type checking | MIT | PyPI, 2026-12-07 | As above | |
| import-linter | 2.17 (dev) | Import-boundary contracts | BSD-2-Clause | PyPI, 2026-12-07 | Contracts pass (WI-001 C8) | Named in `docs/process/sdlc.md` section 5 |
| yt-dlp[default,deno] | 2026.12.6 | The download stage: video details and audio download (`download/youtube.py`); finding a channel's ID from a handle or a `/c/` or `/user/` URL (`channels/youtube.py`, WI-009) | Unlicense | PyPI, 2026-12-08 (released 2026-12-06) | `uv sync --locked` on CPython 3.15.2; the download tests fake yt-dlp at its edge, so nothing here has run against YouTube (WI-011) | Spec §18.1 and §19.8: `default` brings yt-dlp-ejs 0.9.0 (Unlicense AND MIT AND ISC), the exact version this release requires, and `deno` the Deno runtime 2.9.8 (MIT), both pinned by `uv.lock`. `default` also brings brotli 1.2.1 (MIT), pycryptodomex 3.24.2 (BSD and public domain), websockets 17.4 (BSD-3-Clause) and mutagen 1.48.1 (**GPL-2.0-or-later**: a note for the licence review, OD-25). All have CPython 3.15 or pure-Python wheels. WI-009's channel lookup uses the same install; its tests use a fake resolver, so the lookup has not run against YouTube either. Ships no type information; mypy treats it as untyped (`pyproject.toml`) |
| FFmpeg | system binary (9.1 on the developer machine, Homebrew) | Converting the download to 16 kHz mono WAV (`download/conversion.py`) | LGPL-2.1-or-later or GPL, by build | `ffmpeg -version`, 2026-12-08 | The conversion tests run against it when it is installed and are skipped otherwise (WI-011) | Spec §18.1 and §18.4. Not yet in any image: the worker image that runs the download stage adds the Debian package, with its build licence noted for OD-25 |

## Python packages (transcription worker, `asr/`)

Pinned exactly in `asr/pyproject.toml`, with the backend as a path dependency; the whole tree in `asr/uv.lock`, resolved with `uv lock` on 2026-12-08 (WI-014). **Not installed and not run:** for this slice the owner ruled out installing ML packages and downloading weights. `uv lock` read package metadata only (PyPI and PyTorch's index both serve it separately; the resolution cache held 29 MB afterwards). Compatibility evidence is therefore limited to the resolution: every row has a CPython 3.15 or pure-Python wheel. The adapter that uses them (`backend/src/n2watch/asr/transformers_models.py`) is type-checked against them as untyped modules and runs first in M3 slice 7. Spec §18.4 and ADR-0001: transformers-native loading; the versions are those Dongle runs (§19.10), re-checked here.

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| CPython (asr) | 3.15.2 | `asr/.python-version`, the backend's | PSF-2.0 | As the backend | Resolution only | Spec §18 suggests 3.12 for the `qwen-asr` route, which ADR-0001 did not take. The environment holds the backend's code, which requires 3.15, and torch 2.15.0 publishes CPython 3.15 wheels; Dongle ran 3.14, never 3.15 |
| torch | 2.15.0 (PyPI on macOS and Windows), 2.15.0+cpu (download.pytorch.org/whl/cpu on Linux) | Recognition and alignment (`asr/transformers_models.py`) | BSD-3-Clause, with Apache-2.0, BSD-2-Clause and LLVM-exception parts | PyPI and download.pytorch.org/whl/cpu, 2026-12-08 (released 2026-10-28; latest stable) | Resolution only; cp315 wheels for macOS arm64, manylinux x86_64 and aarch64 | The Linux CPU index keeps several GB of CUDA libraries out (spec §19.10); a GPU build is OD-18. Not run on Python 3.15 anywhere yet |
| transformers | 5.26.0 | `AutoProcessor`, `AutoModelForMultimodalLM`, `AutoModelForTokenClassification` for the `-hf` checkpoints | Apache-2.0 | PyPI, 2026-12-08 (released 2026-12-04; latest stable) | Resolution only | The version Dongle runs. Its Qwen3-ASR calls (`apply_transcription_request`, `decode(..., return_format="parsed")`, `prepare_forced_aligner_inputs`, `decode_forced_alignment`) have no test without the weights. Brings huggingface-hub 2.6.0, tokenizers 0.23.3, safetensors 0.8.0 and kernels 0.19.1 (all Apache-2.0) |
| numpy | 2.5.5 | Wraps the decoded samples for the processors | BSD-3-Clause (with 0BSD, MIT, Zlib and CC0 parts) | PyPI, 2026-12-08 (released 2026-11-15) | Resolution only | The backend itself does without numpy (WI-005) |
| Qwen/Qwen3-ASR-0.6B-hf, Qwen/Qwen3-ASR-1.7B-hf, Qwen/Qwen3-ForcedAligner-0.6B-hf | revision not pinned yet | Model weights, through `N2WATCH_TRANSCRIPTION_MODEL_REVISION` and `N2WATCH_TRANSCRIPTION_ALIGNER_REVISION` | Not checked (OD-25) | Not checked: no request was made to the model hub in WI-014 | None | The worker refuses to load a model without a 40-character commit (ADR-0008). Look up the commits and the weights' licence when they are first downloaded (M3 slice 7) |

## Frontend (Node and npm packages)

Pinned exactly in `frontend/package.json` (`save-exact`); the whole tree in `frontend/pnpm-lock.yaml`. Checked on registry.npmjs.org on 2026-12-07. Compatibility evidence for every row: `pnpm install --frozen-lockfile` on Node 26.14.0, and format check, lint, type check, the Vitest tests and `next build` pass (WI-001).

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| Node.js | 26.14.0 LTS | `frontend/.node-version`, `engines`, frontend image | MIT | nodejs.org/dist/index.json, 2026-12-07 | As above | Same as spec §18. Installed with fnm 1.39.0 |
| fnm | 1.39.0 | Node version on the developer machine | GPL-3.0 | Installed version, 2026-12-07 | As above | Same as spec §18. Not used in containers or CI |
| pnpm | 12.26.0 | `packageManager` | MIT | npm registry, 2026-12-07 (released 2026-12-02) | As above | Spec §18 said 12.27.0, which does not exist; corrected in the spec |
| next | 16.5.0 | Frontend framework, `output: "standalone"` | MIT | npm registry, 2026-12-07 (released 2026-12-02) | As above | Same as spec §18. 16.5.1 was published on the day of checking (release age) |
| react, react-dom | 19.3.1 | Frontend | MIT | npm registry, 2026-12-07 (released 2026-10-14) | As above | Kept identical |
| tailwindcss, @tailwindcss/postcss | 4.3.5 (dev) | Styles | MIT | npm registry, 2026-12-07 | As above | |
| typescript | 6.0.3 (dev) | Type checking | Apache-2.0 | npm registry, 2026-12-07 | As above | 7.0.2 is the latest, but typescript-eslint 8.74 and eslint-config-next 16.5 require TypeScript below 6.1 |
| @types/node | 26.6.11 (dev) | Types for Node 26 | MIT | npm registry, 2026-12-07 | As above | |
| @types/react | 19.3.3 (dev) | Types | MIT | npm registry, 2026-12-07 | As above | |
| @types/react-dom | 19.3.0 (dev) | Types | MIT | npm registry, 2026-12-07 | As above | |
| eslint | 10.16.0 (dev) | Lint | MIT | npm registry, 2026-12-07 | Lint runs; a jsx-a11y rule and both import-boundary rules fire on deliberate faults (WI-001) | ESLint 9 is marked unsupported. eslint-plugin-import, eslint-plugin-jsx-a11y and eslint-plugin-react (bundled by eslint-config-next) still declare ESLint ≤ 9; allowed in `frontend/pnpm-workspace.yaml` with the reason |
| eslint-config-next | 16.5.0 (dev) | Next.js, React, react-hooks, jsx-a11y and import rules | MIT | npm registry, 2026-12-07 | As above | Same version as next |
| eslint-plugin-jsx-a11y | 6.10.2 (dev) | Its recommended rule set, on top of the few eslint-config-next enables | MIT | npm registry, 2026-12-07 (released 2024-10-26) | As above | Last release in 2024; watch for ESLint 10 support |
| typescript-eslint | 8.74.0 (dev) | `recommended-type-checked` and `stylistic-type-checked` | MIT | npm registry, 2026-12-07 | As above | |
| prettier | 3.10.2 (dev) | Format | MIT | npm registry, 2026-12-07 | As above | |
| prettier-plugin-tailwindcss | 0.8.1 (dev) | Class sorting | MIT | npm registry, 2026-12-07 | As above | Resolved by path in `prettier.config.mjs`, so the hooks can run Prettier from the repository root |
| openapi-typescript | 7.13.0 (dev) | Frontend wire types generated from the API's OpenAPI schema (`scripts/api-types.sh`) | MIT | npm registry, 2026-12-08 (released 2026-02-11) | Generated `schema.ts` passes `tsc`; the drift check in `make check` fails on a stale file and passes once regenerated (WI-003) | Declares a TypeScript 5 peer; allowed for 6 in `pnpm-workspace.yaml`, since it only emits text |
| vitest | 5.1.2 (dev) | Unit and component tests | MIT | npm registry, 2026-12-07 | As above | |

Added in WI-004 (page shell). Checked on registry.npmjs.org on 2026-12-07. Compatibility evidence for every row: `pnpm install` with the release-age policy, `make check` (format, lint, types, Vitest) and `make browser-test` pass, and `next build` succeeds (WI-004).

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| shadcn (CLI) | 4.24.1 (dev) | `pnpm exec shadcn add <component>`, configured by `frontend/components.json` to write to `src/shared/ui` | MIT | npm registry, 2026-12-07 (released 2026-12-04) | As above | Spec §18.1. Style `new-york` with Radix and Lucide; the newer presets bring web fonts the brief rules out. A dev dependency, so its own dependencies are locked |
| radix-ui | 1.8.2 | Primitives under the shadcn/ui components (menu, slot) | MIT | npm registry, 2026-12-07 (released 2026-12-04; 1.8.3 was too young) | As above | Installed by the shadcn CLI |
| react-hook-form | 7.93.0 | Forms (OD-28); first used by the Login form | MIT | npm registry, 2026-12-08 (released 2026-12-05) | Login form component tests and browser tests (WI-006) | |
| zod | 4.6.7 | Form validation schemas (OD-28) | MIT | npm registry, 2026-12-08 (released 2026-10-12) | As above | |
| @tanstack/react-query | 5.108.6 | Server data on the pages (OD-28); first used by the Channels page, its provider in the signed-in layout | MIT | npm registry, 2026-12-08 (released 2026-12-06) | Channels component tests and browser tests (WI-009) | Spec §18.1. Brings @tanstack/query-core 5.108.6 (MIT). Peer React ^18 or ^19 |
| @hookform/resolvers | 7.0.12 | Connects zod schemas to react-hook-form | MIT | npm registry, 2026-12-08 (released 2026-12-04) | As above | Its other validator peers are optional and not installed |
| class-variance-authority | 0.7.1 | Variants in the shadcn/ui components | Apache-2.0 | npm registry, 2026-12-07 (released 2024-11-26) | As above | Installed by the shadcn CLI. No release since 2024 |
| cn | 0.5.2 | `cn()` class merging in the shadcn/ui components | MIT | npm registry, 2026-12-07 (released 2026-11-02); repository github.com/shadcn-ui/cn, published by shadcn | As above | shadcn 4.24 writes `import { cn } from "cn"` into every component it adds, replacing clsx and tailwind-merge; accepted so that each later `shadcn add` works unchanged. Before 1.0 |
| lucide-react | 1.88.0 | Icons (OD-28) | ISC | npm registry, 2026-12-07 (released 2026-12-05) | As above | Spec §18.1. Releases almost daily |
| tw-animate-css | 1.4.0 (dev) | Open and close animations of the shadcn/ui components, imported in `globals.css` | MIT | npm registry, 2026-12-07 (released 2025-09-24) | As above | Switched off under reduced motion by `globals.css` |
| @testing-library/react | 16.3.3 (dev) | Component tests | MIT | npm registry, 2026-12-07 (released 2026-08-27) | As above | Spec §18.1 |
| @testing-library/dom | 10.4.2 (dev) | Peer dependency of @testing-library/react | MIT | npm registry, 2026-12-07 (released 2026-09-13) | As above | |
| jsdom | 31.0.1 (dev) | The DOM for Vitest component tests (`environment: "jsdom"`) | MIT | npm registry, 2026-12-07 (released 2026-11-13) | As above | Not in the spec; needed by Testing Library. Its optional canvas peer is not installed |
| @playwright/test | 1.65.2 (dev) | Browser tests and screenshots (`frontend/e2e/`), run inside the Playwright image below | Apache-2.0 | npm registry, 2026-12-07 (released 2026-12-01) | As above | Spec §18.1. Must match the image tag; change both together. No browser is installed on the host |
| @axe-core/playwright | 4.14.1 (dev) | Accessibility check in `e2e/accessibility.spec.ts` (WCAG 2.0 to 2.2 A and AA, target size included) | MPL-2.0 | npm registry, 2026-12-07 (released 2026-11-24) | As above | Named in `docs/process/sdlc.md`. Brings axe-core 4.14.1 (MPL-2.0); used unmodified, a note for the licence review (OD-25) |

## Images

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| gitleaks | v8.30.1, `ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f` (index digest; amd64 and arm64) | Pre-commit secret scan on staged changes; CI later | MIT | github.com/gitleaks/gitleaks releases (published 2026-03-21) and `docker buildx imagetools inspect`, 2026-12-07 | Rejects a staged fake GitHub token; passes the clean tree (WI-001 C9) | Owner's choice (WI-001). Last release is March 2026; commits continue (latest 2026-10-23). Inside the container git must be told the mount is a safe directory, or gitleaks passes without scanning |
| postgres | 19.0-trixie, `postgres@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e` (index digest) | `postgres` service in `compose.yaml`; integration tests (read from `compose.yaml`) | PostgreSQL Licence | Docker Hub tags and `docker buildx imagetools inspect`, 2026-12-07 (tag updated 2026-11-26) | Integration tests and the migration test pass on it | OD-04 first choice (19.0). Debian trixie rather than Alpine, so that collation and text handling come from glibc |
| redis | 8.12.1-trixie, `redis@sha256:0bcd6f821eb9c2f05eb90b2442f3dde12785a76d006f57b1c524a2ced486ff96` (index digest; amd64 and arm64) | `redis` service in `compose.yaml`; integration tests (read from `compose.yaml`) | AGPL-3.0 option of Redis Open Source 8 (also RSALv2 and SSPLv1); image: Debian packages under their own licences | Docker Hub tags and `docker buildx imagetools inspect`, 2026-12-08 (tag updated 2026-12-05) | Queue gate tests; the stack check of WI-008 C7 | Same as spec §18 (8.12.1). Used unmodified as a separate service; the AGPL review is part of OD-25. Started through `bash -c` so that the password reaches `redis-server` on standard input; this also skips the image's module loading, which the broker does not need |
| python | 3.15.2-slim-trixie, `python@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e` (index digest) | Base of `backend/Dockerfile` (build and runtime stages) | PSF-2.0 (image: Debian packages under their own licences) | Docker Hub and `docker buildx imagetools inspect`, 2026-12-07 (tag updated 2026-11-27) | Image builds; `make stack-test` passes | Same Python as `backend/.python-version`; uv is told never to download another |
| uv | 0.13.13, `ghcr.io/astral-sh/uv@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af` (index digest) | `COPY --from` in `backend/Dockerfile` (build stage only) | MIT or Apache-2.0 | `docker buildx imagetools inspect`, 2026-12-07 | Image builds | Not in the runtime image |
| playwright | v1.65.2-noble, `mcr.microsoft.com/playwright@sha256:d25b33f3d4d72b7cdc149823ebe8ced8df5d9cd2ceb543cfc92e1bfac071d2e5` (index digest; amd64 and arm64) | `scripts/browser-test.sh` (`make browser-test`, `make screenshots`): Chromium for the browser tests | Apache-2.0 (image: Ubuntu packages under their own licences) | `docker buildx imagetools inspect`, 2026-12-07 | 27 browser tests pass; screenshots taken (WI-004) | Spec §18.1: pinned to the @playwright/test version. Its fonts are Liberation Sans and WenQuanYi Zen Hei, so screenshots show those, not a user's system faces |
| node | 26.14.0-trixie-slim, `node@sha256:0266f6c9d930c7e62881a56f737231ea23fc02b0e96703da0784a09032f71389` (index digest) | Base of `frontend/Dockerfile` | MIT (image: Debian packages under their own licences) | Docker Hub and `docker buildx imagetools inspect`, 2026-12-07 (tag updated 2026-12-01) | Image builds; `make stack-test` passes | The build stage installs pnpm 12.26.0 with npm; the runtime stage runs as the image's `node` user |

## CI (GitHub Actions)

Pinned to a commit in `.github/workflows/ci.yml`; checked on the GitHub releases pages on 2026-12-07. Not yet run on GitHub: the steps were run locally (WI-001 C14).

| Component | Version | Where it is used | Licence | Source checked and date | Compatibility evidence | Notes and known limits |
|---|---|---|---|---|---|---|
| actions/checkout | v7.0.1 (3d3c42e5aac5ba805825da76410c181273ba90b1) | CI | MIT | GitHub releases, 2026-12-07 | Not yet run | |
| astral-sh/setup-uv | v10.4.2 (36300bab3f61b84e19f32b6bd26b7897f3c7e951) | CI, installs uv 0.13.13 | MIT | GitHub releases, 2026-12-07 | Not yet run | |
| actions/setup-node | v7.2.0 (8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce) | CI, Node from `frontend/.node-version` | MIT | GitHub releases, 2026-12-07 | Not yet run | |
| GitHub runner image | ubuntu-24.04 | CI | — | — | Not yet run | Provides Docker for Testcontainers and the stack test |
