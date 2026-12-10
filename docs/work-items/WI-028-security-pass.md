# WI-028: Every route is proven protected, and dependencies and images are scanned

- **Status:** Done
- **Milestone:** M6 (slice 4, "Security pass")
- **Requirements:** FR-01 (authorisation in every operation; pending, rejected and suspended accounts reach nothing), FR-02 (private settings never leak), FR-15 (webhook SSRF), §12 (Security: dependency updates)
- **Spec sections:** §3, §12, §17.2, §17.8 (the release gate: registration, uniqueness, suspension, CSRF, IDOR, webhook SSRF; dependency and image scanning, SBOM), §18.1 (Trivy), §18.5 (container scans; no unresolved critical vulnerability without a documented, time-limited exception)
- **Depends on:** WI-006, WI-009, WI-010, WI-016, WI-018, WI-019, WI-020, WI-021 (the routes under test; the `two_users` and `two_user_library` fixtures) · no open decision

## Outcome

An administrator preparing the first release can point to one test that walks every route the API registers and proves its protection (sign-in, role, the cross-site guard, and "someone else's is answered as missing"), and that fails as soon as a route is added without saying how it is protected. `make scan` checks the three lockfiles and the images for fixable high and critical vulnerabilities, `make sbom` writes a CycloneDX bill of materials per image, and CI runs the scan on every change.

## In scope

- **The route sweep**, `backend/tests/integration/test_every_route.py`: one table, `ROUTES`, classifies every route as public, signed in, user or administrator, and names the per-user thing a route takes by ID. The tests read the routes from the application itself.
- Checking that the release-gate security rows of `docs/traceability.md` name real, passing tests, and adding the sweep to them.
- **Trivy** through its official image, pinned by version and digest: `make scan` and `make sbom` (`scripts/scan.sh`); `.trivyignore.yaml` for reasoned, dated exceptions; a row in `docs/dependency-baseline.md`.
- A CI step running `make scan`.
- Fixing any vulnerability the tests or the scan reveal.

## Out of scope

- Rate limits beyond those built (WI-029), the operations routes (WI-026) and backup (WI-027): their routes are classified when they merge, by adding lines to `ROUTES`.
- Renovate (spec §18.5): proposing upgrades is a follow-up.
- The licence review of the SBOMs (OD-25, M6 slice 7).
- Scanning the transcription image (`asr` target) and the Ollama image in CI: neither is built or pulled by CI or the default stack. `scripts/scan.sh` scans them by hand when named.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | Every route the application registers has a line in `ROUTES`, and every line names a registered route; every route outside the administration routes that takes an ID (a path parameter, or a query or body field named `channel` or ending in `_id`) says what that ID names, and no other route claims to. A route added without a line fails the sweep | integration (no database) | Routes read with FastAPI's own route walk and the OpenAPI schema; a deliberately added route and an unnamed ID route are reported |
| C2 | Without a live session (no cookie, a made-up token, a signed-out session, an expired session, an account suspended, pending or rejected while its session lived) every route but the public ones answers 401 `not_authenticated`; the public routes answer without a session | integration (written first) | Each kind of missing session against every route |
| C3 | A regular user gets 403 `not_permitted` on every administration route and nothing is changed or audited; an account that must change its password gets 403 `password_change_required` everywhere except `/me`, the password change and signing out | integration (written first) | Every administration route; every user route |
| C4 | Every state-changing route (POST, PUT, PATCH, DELETE), public ones included, refuses a request from another site (`Sec-Fetch-Site: cross-site` or `same-site`, or a foreign `Origin` without it) with 403 `cross_site_request` | integration (written first) | Every unsafe route, three kinds of cross-site request, with an administrator's session |
| C5 | Every route that names a user's own subscription, destination, sync request, or a video or channel visible only to them, answers another user's ID exactly as an ID that names nothing (404, or an empty list for a filter), and the owner's things are unchanged and nothing is sent; no read without an ID (lists, feed, search, settings) shows the second user any of the first user's things | integration (written first) | `two_user_library`; the second user aims every such route at the first user's things; the owner's own answer to each read is not empty; the first user's view before and after |
| C6 | Each release-gate security row in `docs/traceability.md` (registration, uniqueness, suspension, CSRF, IDOR, webhook SSRF) names tests that exist and pass | integration + unit | The named tests run by node ID |
| C7 | `make scan` scans `backend/uv.lock`, `asr/uv.lock`, `frontend/pnpm-lock.yaml` and the backend, frontend, PostgreSQL and Redis images with Trivy (pinned image, never installed on the machine) and fails on a HIGH or CRITICAL vulnerability that has a fix, and on any CRITICAL one (spec §18.5: no unresolved critical without an exception); each finding is fixed or excepted in `.trivyignore.yaml` with a reason and an expiry date | manual (run) | `make scan` before and after the fixes |
| C8 | `make sbom` writes a CycloneDX document for each image into `.local/sbom/` (ignored by git) | manual (run) | `make sbom`; the files listed and read |
| C9 | CI runs `make scan` on every push and pull request | review | The owner reviews the CI change in the pull request |

Failure cases to test: wrong user (C5) · missing permission (C2, C3) · cross-site request (C4) · a route added without protection (C1).

## Approach

**One table, read against the application.** The sweep does not list routes by hand to test them: it asks the application which routes it registers (`fastapi.routing.iter_route_contexts`, the walk FastAPI itself uses) and compares that with `ROUTES`. A route with no line fails C1, so a future route cannot be merged unclassified; a line for a removed route fails too, so the table does not rot. Which parameters name something is read from the OpenAPI schema the frontend's types are generated from: a path parameter, or a query or body field named `channel` or ending in `_id`. Such a route must say what it names, or C1 fails, so that C5 covers it.

**Expectations by class, not by route.** Each class carries its promise: public routes answer without a session; every other route answers 401 without one; administration routes answer 403 to anyone else; only `/me`, the password change and signing out answer an account that must change its password. The cross-site guard is a dependency of the whole application (`core/cross_site.py`), so C4 needs no classification: every unsafe route is tried. The assertions name the problem code, so a route that answered 401 or 403 for another reason (a missing body, a different check) would not pass by accident.

**Someone else's is missing.** For each route that names something, the second user of `two_user_library` sends the first user's ID and an ID that names nothing, in the place the route takes it (path, query or body); the two answers must be identical apart from the request ID, and must be a 404 or an empty list. The first user's lists and things are read before and after, and the fake chat platforms must have received nothing.

**Trivy through its image, seeing as little as possible.** As gitleaks is: `aquasec/trivy` pinned by version and index digest, run with `docker run`, nothing installed. The scanner is a third party's program, so it never sees the repository (whose `.env` holds the notification key and the database passwords) and has no network while it scans: it downloads its vulnerability database first with only `.local/trivy-cache/` mounted, then scans with `--network none` copies of the lockfiles (with the manifests that mark development packages) and of `.trivyignore.yaml`, and images saved to files, so it needs no Docker socket either. Images built from this tree get their own tags (`nt2w-backend:scan`, `nt2w-frontend:scan`), so that the tags other stacks use are not replaced. Development packages are scanned too (`--include-dev-deps`): they run on developer machines and in CI. Two gates: `--severity HIGH,CRITICAL --ignore-unfixed` (what has a fix), and `--severity CRITICAL` (a critical with no fix is unresolved too, spec §18.5); both `--exit-code 1`. Exceptions live in `.trivyignore.yaml`, each with a statement and `expired_at`, after which the scan fails again.

## Steps

1. This work item.
2. The route sweep, written first, run against the existing routes (C1 to C5); fix what it finds.
3. The traceability rows checked and completed (C6).
4. Trivy: baseline row, `scripts/scan.sh`, `make scan`, `make sbom`; run; fix or except each finding (C7, C8).
5. CI step (C9).
6. Done-check: change-reviewer and security-reviewer.

## Progress

2026-12-09: started. The branch was fast-forwarded to `part-two` (697a8d5) before the first commit.

2026-12-10: built as planned.

- **The sweep** (`backend/tests/integration/test_every_route.py`, 11 tests) passed against the existing routes on its first run: it found no route that was unprotected, open to another user, or reachable from another site. Mutation checks (below) show that each of its tests fails when the protection it checks is removed.
- **The scan** found no vulnerability in the three lockfiles. In the images it found HIGH vulnerabilities with fixes in four places, and later, once critical vulnerabilities without a fix were gated too, one more; see "Scan findings" below. Two were fixed by removing tools the images do not need at run time; the rest are dated exceptions.
- **The traceability rows** all named tests that exist and pass; the sweep was added to the suspension, CSRF and IDOR rows, and the sync-request and video tests to the IDOR row.

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

### Decisions taken under the owner's delegation, confirmed by the owner on 2026-12-10 (pull request #3)

- **Four classes**: public, signed in (an account that must still change its password may use it), user, administrator. Signing out is public: it works without a session.
- **What counts as an ID** for C1: a path parameter, or a query or body field named `channel` or ending in `_id`. Following a channel (`POST /subscriptions`, body `channel`) names any YouTube channel, which anyone may follow: it is marked `ANY_YOUTUBE_CHANNEL`, which C5 skips.
- **The filters** `/videos?channel=` and `/search?channel=` are in C5: another user's channel is answered as a channel that does not exist (an empty list). C5 also checks that the owner's own answer to each read is not empty, so that no line passes vacuously.
- **Routes are read with `fastapi.routing.iter_route_contexts`**, the walk FastAPI 0.165 uses for its own route lookups (since that version `app.routes` holds included routers, not their routes). A mounted application has no methods and is listed as `ANY`, so it must be classified too.
- **`sign_in_new_user`** in `backend/tests/integration/conftest.py` is now public and takes a role and `must_change_password`; `two_users` uses it as before.
- **Trivy is run from `aquasec/trivy` pinned by digest**, never installed and not through a GitHub Action. Development packages are scanned too. Images built from this tree are tagged `nt2w-backend:scan` and `nt2w-frontend:scan`, so that a stack using `nt2w-*:local` is not changed under it.
- **The transcription image and Ollama are not in `make scan`**: neither is built or pulled by the default stack or CI. `scripts/scan.sh scan <image>` adds one by hand.
- **No pip or npm at run time.** The backend's `app` and `asr` stages uninstall the base image's pip, and the frontend's runtime stage deletes npm and npx. Both were the only source of the language-package findings, and nothing at run time uses them.
- **Debian fixes not yet in any official image are dated exceptions**, not `apt-get upgrade` in our Dockerfiles: an upgrade at build time would make the images depend on the day they were built, against "pinned, never floating". When the official images are rebuilt, the digests move through the dependency procedure.
- **CI step after the stack test**, so that the image builds reuse its layers. The owner reviewed this CI change in pull request #3, where the step passed.

## Scan findings and what was done

`make scan`, 2026-12-09, before the fixes: lockfiles of `backend/`, `asr/` and `frontend/` clean (development packages included); images: backend 9 OS + 5 language, frontend 7 OS + 22 language, postgres 12 OS + 26 in `gosu`, redis 2 OS (HIGH, and one CRITICAL in `gosu`; all with a fixed version).

| Finding | Where | What was done |
|---|---|---|
| urllib3 2.7.0 (CVE-2026-97687, CVE-2026-97689), msgpack 1.1.2 (CVE-2026-114613, GHSA-6v7p-g79w-8964), setuptools 70.3.0 (CVE-2025-47273) | pip's vendored packages in the python base image (`/usr/local/lib/python3.15/site-packages/pip`); the application's own urllib3 is 2.8.0 | **Fixed**: pip uninstalled from the `app` and `asr` stages (`backend/Dockerfile`) |
| tar 7.5.22 (22 CVEs, fixed in 7.5.24 to 8.0.2) | npm's bundled packages in the node base image (`/usr/local/lib/node_modules/npm`) | **Fixed**: npm and npx removed from the runtime stage (`frontend/Dockerfile`) |
| glibc CVE-2026-136270; OpenSSL CVE-2026-107494, CVE-2026-124709 | Debian trixie packages in all four images; fixed in Debian (2.41-12+deb13u6, 3.5.10-1~deb13u1) | **Exception until 2027-01-09** in `.trivyignore.yaml`: the pinned digests of python, node, postgres and redis were each tag's newest on 2026-12-09, so no image with the fix exists. Not reachable: OUTPUT_CHARSET comes from whoever starts the process; nothing uses OpenSSL's QUIC. Move the digests when the images are rebuilt |
| zstd CVE-2026-124851 | Debian's libzstd1 in all four images; fixed in 1.5.7+dfsg-1+deb13u1 | **Exception until 2027-01-09**, as above, but reachable: on Python 3.15 httpx2 offers zstd and decodes such responses with the system's libzstd (`_zstd` links `/lib/aarch64-linux-gnu/libzstd.so.1`, checked with `ldd` in the backend image). Only the approved chat platforms over TLS and the operator's summary model can send one. Which zstd function the advisory affects was not checked |
| Go standard library in `gosu` (go 1.24.6; 26 CVEs, one CRITICAL) | `usr/local/bin/gosu` in the postgres image | **Exception until 2027-03-09**, scoped to that path: gosu runs once at container start with the image's own arguments and replaces itself with postgres; it handles no network or outside input |

| libxml2 CVE-2026-6653 (CRITICAL, no fix) | Debian's libxml2 in the postgres image | **Exception until 2027-01-09**: PostgreSQL reaches libxml2 only through its XML type and functions, which NT2W never uses, and only NT2W's own services send it SQL |

After the fixes and exceptions, `make scan` exits 0. By hand, `scripts/scan.sh scan ollama/ollama:0.40.21` (the local Ollama image) found nothing in its Ubuntu 24.04 packages or the `ollama` binary under the first gate (2026-12-09, before the critical gate was added). The transcription image was not built or scanned.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added (nothing user-facing was added; C5 is this check for every route)
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (Trivy is listed in spec §18.1)
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-09 and 2026-12-10, on branch `worktree-agent-a130a2f580c8d183a` (from `part-two` at 697a8d5).

- `cd backend && uv run --locked pytest tests/integration/test_every_route.py`: 12 passed (C1 to C5). It passed against the existing routes on its first run.
- Mutation checks (one change by hand, the sweep run, the change undone with `git checkout`): the application's CSRF dependency removed, C4 failed (3 of 3); the owner condition dropped from the subscription lookup, C5 failed; `User.status == ACTIVE` dropped from the session lookup, C2 failed; the role check in `administrator` disabled, C3 failed; the password-change check in `current_user` disabled, C3 failed; the preferences routes given `SignedInUser`, C3 failed; the access rule dropped from search, C5 failed (it did not before the owner's-answer check: change review, finding 1); the owner condition dropped from the destinations list, the list check of C5 failed; the access rule dropped from the video lists, both C5 tests failed.
- C6: `uv run --locked pytest` on `test_administration.py`, `test_accounts.py`, `test_subscriptions.py`, `test_notification_destinations.py`, `scheduling/test_sync_requests.py`, `test_library_access.py`, `unit/test_cross_site.py`, `unit/notifications/test_sending.py`, `unit/notifications/test_destination_fields.py` and the sweep: 313 passed. Every test named in the six release-gate security rows exists (the `test_c…_` families checked by name); the frontend test `a request for an account waits, …` exists in `frontend/e2e/admin.spec.ts` and passed in `make browser-test` below.
- C7: `make scan`, first run: exit 1 with the findings above. After the image fixes and `.trivyignore.yaml`: exit 0. The exceptions were checked to bite: with the Debian entries' `expired_at` set to 2026-12-01 and the gosu entries' `paths` changed, `make scan` exited 1 and reported them again. After the review's changes (no repository mount, `--network none`, the critical gate): exit 1 on libxml2 CVE-2026-6653, then exit 0 with its exception.
- C8: `make sbom`: exit 0; `.local/sbom/backend.cdx.json` (147 components), `frontend.cdx.json` (98), `postgres.cdx.json` (154), `redis.cdx.json` (79), each CycloneDX 1.7. `git status` shows nothing under `.local/`.
- Images without pip and npm: `docker run nt2w-backend:scan` imports `nt2w.main` and `nt2w.worker_main`, `alembic --help` runs, `pip` is not found; `nt2w-frontend:scan` serves `/` (500 without an API, as expected) and has no `npm`. `make browser-test` (its own stack, built from this tree): exit 0, 163 passed, 5 skipped.
- `make check` after the last code change (2026-12-10): exit 0. "242 files already formatted", "All checks passed!", "Contracts: 1 kept, 0 broken.", "Success: no issues found in 242 source files", "1441 passed in 162.49s", Vitest "Test Files 20 passed (20)", "Tests 221 passed (221)", Prettier clean, API types unchanged.
- Reviews:
  - change-reviewer: ready after small fixes. (1) The C5 search line could not fail: its query matched nothing in the first user's channel. Fixed: the query is `新加坡`, and C5 now asserts that the owner's own answer to every read is not empty. (2) Two notes said the scan fails on an exception that "no longer matches"; Trivy does not report unused entries. Fixed: the notes say what was checked, and `.trivyignore.yaml` says to review entries by their date. (3) The docstring missed `NOTHING_BY`. Fixed. (4) `scripts/scan.sh` checked its mode only after building, and could leave saved images behind. Fixed: the mode is checked first, the files are removed by a `trap`.
  - security-reviewer: no access-control defect; every line of `ROUTES` matches its route. (1, medium) The scanner had the whole repository mounted, `.env` included, with a network. Fixed: it reads copies of the lockfiles only and scans with no network; the database is downloaded in a separate step with only its cache mounted. (2, low) `--ignore-unfixed` let a critical without a fix through, against spec §18.5. Fixed: a second gate fails on any CRITICAL; it found libxml2 CVE-2026-6653, now an exception. (3, low) The zstd exception's reason was false: httpx2 decodes zstd from outside. Fixed: its own entry with the true reason, the link to the system libzstd checked with `ldd`. Tests missing: a list route losing its user filter would not have been caught. Fixed: `test_c5_no_read_without_an_id_shows_another_users_things`. The sweep's ID detection by name is documented in the module's docstring as a limit.

Not verified: the scan in CI (it has not run on GitHub; the owner reviews the CI step in the pull request); `make stack-test` (owned by another session) with the changed Dockerfiles, though `make browser-test` built and ran both images; what the excepted advisories affect in detail (their text was not read beyond Trivy's titles); the transcription image (`asr` target), neither built nor scanned; the CVE identifiers and dates are as Trivy's database of 2026-12-09 gives them.

## Follow-ups

- **Classify the routes WI-026 (operations, `/metrics`), WI-027 (backup) and WI-029 (purge, limits) add**, when they merge: one line in `ROUTES` each. `/metrics`, readable with an administrator's session or a bearer token, fits `ADMIN` if it answers 401 without either and 403 to a regular user; a bearer-only route needs a class of its own and a test of its promise.
- **Move the base image digests** when python, node, postgres and redis are rebuilt with Debian's fixes, then delete the Debian entries of `.trivyignore.yaml` (by 2027-01-09). Renovate (spec §18.5) would propose this.
- **Scan the transcription image** (`scripts/scan.sh scan nt2w-transcription:local`) after its first build; it handles untrusted media.
- The SBOMs name their image by the saved file (`/inputs/backend.tar`); the licence review (OD-25, M6 slice 7) may want the image reference and digest in them.
- Optionally stop the platform client offering zstd (`Accept-Encoding`), which would make the zstd exception unreachable.
- Spec: none needed. The criteria follow §17.8 and §18.5 as written.
