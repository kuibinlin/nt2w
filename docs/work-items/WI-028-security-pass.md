# WI-028: Every route is proven protected, and dependencies and images are scanned

- **Status:** In progress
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
| C5 | Every route that names a user's own subscription, destination, sync request, or a video or channel visible only to them, answers another user's ID exactly as an ID that names nothing (404, or an empty list for a filter), and the owner's things are unchanged and nothing is sent | integration (written first) | `two_user_library`; the second user aims every such route at the first user's things; the first user's view before and after |
| C6 | Each release-gate security row in `docs/traceability.md` (registration, uniqueness, suspension, CSRF, IDOR, webhook SSRF) names tests that exist and pass | integration + unit | The named tests run by node ID |
| C7 | `make scan` scans `backend/uv.lock`, `asr/uv.lock`, `frontend/pnpm-lock.yaml` and the backend, frontend, PostgreSQL and Redis images with Trivy (pinned image, never installed on the machine) and fails on a HIGH or CRITICAL vulnerability that has a fix; each finding is fixed or excepted in `.trivyignore.yaml` with a reason and an expiry date | manual (run) | `make scan` before and after the fixes |
| C8 | `make sbom` writes a CycloneDX document for each image into `.local/sbom/` (ignored by git) | manual (run) | `make sbom`; the files listed and read |
| C9 | CI runs `make scan` on every push and pull request | review | The owner reviews the CI change in the pull request |

Failure cases to test: wrong user (C5) · missing permission (C2, C3) · cross-site request (C4) · a route added without protection (C1).

## Approach

**One table, read against the application.** The sweep does not list routes by hand to test them: it asks the application which routes it registers (`fastapi.routing.iter_route_contexts`, the walk FastAPI itself uses) and compares that with `ROUTES`. A route with no line fails C1, so a future route cannot be merged unclassified; a line for a removed route fails too, so the table does not rot. Which parameters name something is read from the OpenAPI schema the frontend's types are generated from: a path parameter, or a query or body field named `channel` or ending in `_id`. Such a route must say what it names, or C1 fails, so that C5 covers it.

**Expectations by class, not by route.** Each class carries its promise: public routes answer without a session; every other route answers 401 without one; administration routes answer 403 to anyone else; only `/me`, the password change and signing out answer an account that must change its password. The cross-site guard is a dependency of the whole application (`core/cross_site.py`), so C4 needs no classification: every unsafe route is tried. The assertions name the problem code, so a route that answered 401 or 403 for another reason (a missing body, a different check) would not pass by accident.

**Someone else's is missing.** For each route that names something, the second user of `two_user_library` sends the first user's ID and an ID that names nothing, in the place the route takes it (path, query or body); the two answers must be identical apart from the request ID, and must be a 404 or an empty list. The first user's lists and things are read before and after, and the fake chat platforms must have received nothing.

**Trivy through its image.** As gitleaks is: `aquasec/trivy` pinned by version and index digest, run with `docker run`, nothing installed. Lockfiles are scanned in place (`trivy fs` on each project folder, skipping installed packages); images built from this tree are built under their own tags (`nt2w-backend:scan`, `nt2w-frontend:scan`, so that the tags other stacks use are not replaced), saved to a file and scanned from it, so the scanner needs no Docker socket; the pinned PostgreSQL and Redis images are read from their registry. Trivy's vulnerability database is cached in `.local/trivy-cache/`. The gate is `--severity HIGH,CRITICAL --ignore-unfixed --exit-code 1`: only what has a fix fails, as asked. Exceptions live in `.trivyignore.yaml`, each with a statement and `expired_at`, after which the scan fails again.

## Steps

1. This work item.
2. The route sweep, written first, run against the existing routes (C1 to C5); fix what it finds.
3. The traceability rows checked and completed (C6).
4. Trivy: baseline row, `scripts/scan.sh`, `make scan`, `make sbom`; run; fix or except each finding (C7, C8).
5. CI step (C9).
6. Done-check: change-reviewer and security-reviewer.

## Progress

2026-12-09: started.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check)
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
