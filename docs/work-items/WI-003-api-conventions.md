# WI-003: Every API error answers in one documented format, and the frontend's wire types come from the API

- **Status:** Done
- **Milestone:** M1
- **Requirements:** §11 (API conventions), §12 (interface, security)
- **Spec sections:** §11, §12, §17.8
- **Depends on:** WI-002 · decisions OD-07 (ADR-0002), OD-27 (generated types)

## Outcome

A developer writing the next route raises one exception and gets a correct RFC 9457 problem response with a stable `code` and the request's ID. A client never sees a stack trace or an HTML error page, and the frontend's TypeScript types for every request and response are generated from the API, so that a change on one side that breaks the other fails `make check`.

## In scope

- `core/problems.py`: the `Problem` model, `ProblemCode`, `ProblemError` for routes and services to raise, and handlers for Starlette's 404 and 405 and FastAPI's validation errors.
- The handler of last resort in the request-context middleware: an unexpected exception is logged with the request ID and answered as a 500 problem carrying that ID, in the body and the `X-Request-ID` header.
- Validation problems name each field at fault (`body.email`) and never repeat the submitted value, which may be a password.
- The OpenAPI schema declares the problem response for every route.
- `nt2w.openapi` prints the schema without a database; `scripts/api-types.sh` turns it into `frontend/src/shared/api/schema.ts` with openapi-typescript; `make api-types` regenerates it and `make check` fails while it is stale.
- Paths are `/api/<resource>` without a version segment (spec §11 note).

## Out of scope

- The cursor-pagination helper and UUID path parsing: built with the first list endpoint and the first resource route (M1 slices 5 and 6), since neither has a caller yet.
- A typed fetch client in the frontend: built with the first page that calls the API (M1 slice 5, login).
- 401, 403 and 409 codes: added with the routes that need them (accounts, slice 5).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | An unknown path answers 404 `application/problem+json` with `code: not_found` and the request ID | unit | Request a path that does not exist |
| C2 | A wrong method answers 405 with `code: method_not_allowed` | unit | `DELETE /health` |
| C3 | A `ProblemError` raised in a route keeps its status, code and detail | unit | A test route raises one |
| C4 | Invalid input answers 422 `validation_failed` with one entry per field and without the submitted value | unit | Post a body with a bad field holding a recognisable value |
| C5 | An unexpected exception answers 500 `internal_error` without its message; the log line holds the exception and the same request ID as the body and the header | unit | A test route raises `RuntimeError("secret detail")` |
| C6 | The committed frontend types match the API; `make check` fails when they do not | manual, dated | Change a schema field, run the check, regenerate, run again |

## Approach

Starlette's exception handlers cover what FastAPI raises itself. An exception nothing handles reaches the middleware, which already holds the request ID, so the 500 is written there: `ServerErrorMiddleware` would answer outside our context, without the ID. The problem model lives in `core` because every feature raises it. The OpenAPI printer builds the app with a placeholder database address; nothing connects until a request arrives.

## Steps

1. Problem model and handlers, with tests (C1 to C4).
2. Handler of last resort in the middleware (C5).
3. OpenAPI printer, openapi-typescript through `/dependency`, the script, the make targets (C6).
4. Spec note on paths; baseline, roadmap and `CLAUDE.md`.

## Progress

2026-12-08: built and checked; handed over as In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test or a dated manual check
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

2026-12-08, macOS (Apple Silicon), Rancher Desktop.

- `make check`: Ruff "All checks passed!"; import-linter "1 kept, 0 broken"; mypy "no issues found in 23 source files"; pytest "45 passed"; ESLint, `tsc`, Vitest "11 passed"; `scripts/api-types.sh --check` passes.
- C1: `tests/unit/test_problems.py::test_an_unknown_address_is_a_not_found_problem`.
- C2: `test_a_wrong_method_is_a_method_not_allowed_problem`.
- C3: `test_a_raised_problem_error_keeps_its_status_code_and_detail`.
- C4: `test_invalid_input_lists_each_field_without_repeating_the_input`.
- C5: `test_an_unexpected_failure_is_logged_with_its_request_id_and_hidden_from_the_client`.
- C6, by hand on 2026-12-07: with a field added to `HealthReport`, `scripts/api-types.sh --check` failed with "out of date with the API: run make api-types"; after `make api-types` it passed. The field was then removed and the types regenerated.
- After the review: `make check` again, Ruff clean, mypy "no issues found in 24 source files", pytest "48 passed", Vitest "11 passed", API types up to date.
- Not verified: the types are not yet used by any frontend code, so a breaking change is caught only as a stale file, not as a type error. That starts with the first page that calls the API.

### Independent review

`change-reviewer`, 2026-12-08: "ready after small fixes". Each finding checked against the code:

- **A body FastAPI cannot parse became a 500 and an error line** (real): FastAPI raises its own 400 and 413 `HTTPException`s. Every 4xx from the framework is now a client problem (`bad_request` unless it is a 404 or 405); only a 5xx is logged and answered as `internal_error`. `test_a_body_that_cannot_be_parsed_is_a_bad_request_problem`.
- **The 405 lost its `Allow` header** (real, RFC 9110 requires it): the framework's headers are kept. The C2 test asserts `Allow` and the media type.
- **The schema filed problems under `application/json`** (real): `nt2w.openapi` now declares them as `application/problem+json`; `tests/unit/test_openapi.py` checks every operation; the types were regenerated.
- **A failure after the response started was untested** (fair): `test_a_failure_after_the_response_has_started_is_logged_once_with_its_request_id`. It re-raises, so the server also logs it, without the ID; that second line is the server's and is left alone.
- **A validator's message could quote the value** (fair): the handler's comment says custom messages must not.
- **The C4 test's secret sat in a valid field** (real): the password is now the wrongly typed field, the bad query value is asserted absent too, and the fields are compared as an ordered list.
- **`ProblemError` invited service functions to import FastAPI** (real, against `.claude/rules/backend.md`): its docstring now limits it to routes and their dependencies; services raise domain errors.
- **ADR-0002 says pagination is written in this slice** (a disagreement in timing, not in the decision): the cursor and page size are deferred to the first list endpoint (roadmap row 3 says why). Raised with the owner at hand-over; the ADR is not edited.

## Follow-ups

- `scripts/api-types.sh` prints openapi-typescript's banner even with `--silent`; harmless noise in `make check`.
