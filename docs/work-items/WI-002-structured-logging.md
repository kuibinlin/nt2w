# WI-002: The backend writes structured, redacted logs in which every line of a request carries its request ID

- **Status:** Done
- **Milestone:** M1
- **Requirements:** §12 (operations, security), §17.8
- **Spec sections:** §12, §17.8, §18.1 (structlog)
- **Depends on:** WI-001

## Outcome

An operator reading `docker compose logs api` sees one JSON object per line, with a UTC timestamp, level, logger, event and the request's ID, and can follow one request from its access line to anything logged while handling it. Passwords, tokens, cookies, webhook URLs, email addresses, database addresses and transcript text never appear in a log line, even when code passes them by mistake.

## In scope

- Settings: `NT2W_LOG_LEVEL` (default `INFO`) and `NT2W_LOG_FORMAT` (`json` default, `console` for reading by eye), validated at start-up like the database address, and listed in `.env.example`.
- `core/logging.py`: structlog over the standard library, configured once at start-up from the settings, so that application, SQLAlchemy and uvicorn records all come out in one format.
- A request-ID middleware: an incoming `X-Request-ID` is kept when it is a short, plain token; otherwise a new random one is made. It is bound for every log line of the request and returned in the response header.
- One access line per request, written by the middleware with method, path (without the query string, which may carry search text), status and duration in milliseconds. Uvicorn's own access log is switched off so that requests are not logged twice.
- A redaction step that replaces the values of sensitive keys and of `SecretStr` values with `[redacted]`.
- The health route's existing warning goes through the new logger.

## Out of scope

- Run, job and video IDs: the same binding mechanism, used from M2 when jobs exist.
- Log rotation, metrics and alerts: M6 slice 2 (operations). Docker's log driver limits are set there.
- The frontend server's logs: Next.js's own output is left as it is until there is something of ours to log.
- Audit events (FR-01): a table, not logs, built with administration in M1 slice 6.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | In `json` format each log line is one JSON object with `timestamp` (UTC, ISO 8601), `level`, `logger` and `event` | unit | Configure logging into a captured stream, log, parse the line |
| C2 | Every line logged while handling a request carries the same `request_id`, which the response returns as `X-Request-ID` | integration | Request through the app with a route that logs; read the captured lines and the header |
| C3 | A well-formed incoming `X-Request-ID` is kept; a missing, overlong or malformed one (spaces, newlines, quotes) is replaced by a new ID | unit | Call the ID function with each case |
| C4 | Values under sensitive keys (password, token, secret, authorization, cookie, webhook, email, database_url, transcript) and any `SecretStr` are written as `[redacted]`, at any nesting depth | unit | Log an event with each; assert the raw value is absent |
| C5 | Each request writes one access line with method, path without query string, status and duration; uvicorn writes none of its own | integration | Request `/health?q=secret-search`; exactly one access line, no `secret-search` in the output |
| C6 | An invalid log level or format stops start-up with a message naming the variable | unit | `load_settings` with bad values |
| C7 | In the running stack, `docker compose logs api` shows JSON lines with a request ID for a request made through the frontend | manual, dated | `make up`, request `/api/health`, read the logs |

Failure cases: bad input (C3, C6); hostile input in a header (C3: a newline must not split a log line).

## Approach

structlog's standard-library integration: `structlog.stdlib.ProcessorFormatter` on the root handler, so that records from uvicorn and SQLAlchemy are formatted by the same chain as our own. `structlog.contextvars` carries the request ID. The middleware is plain ASGI-level Starlette middleware in `core/`, registered in `main.py`. The redaction processor is a pure function with its own unit tests. The application configures logging in `create_app_from_environment`, before the first request, and disables the `uvicorn.access` logger itself (uvicorn's `--no-access-log` flag works by detaching that logger, which reattaching uvicorn's loggers to ours would undo). HTTP client loggers are held at WARNING, because they log full request URLs at INFO.

## Steps

1. Pin structlog through `/dependency`.
2. Settings for level and format, with tests (C6).
3. `core/logging.py`: configuration and the redaction processor, with tests (C1, C4).
4. Request-ID middleware and access line, with tests (C2, C3, C5).
5. Wire into `main.py` and the Dockerfile command; `.env.example`; check the running stack (C7).

## Progress

2026-12-07: built and checked; handed over as In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done. The Done checklist below was left unticked at hand-over; the evidence and the independent review are recorded under it.

## Done checklist

- [ ] Every criterion has a passing test or a dated manual check
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

2026-12-07, macOS (Apple Silicon), Rancher Desktop.

- `make check`: Ruff clean; import-linter 1 kept; mypy "no issues found in 20 source files"; pytest 31 passed; ESLint, `tsc`, Vitest 11 passed.
- C1: `tests/unit/test_logging.py::test_each_line_is_a_json_object_with_timestamp_level_logger_and_event` and `test_standard_library_records_get_the_same_shape`.
- C2: `tests/unit/test_request_context.py::test_every_line_of_a_request_carries_its_id_and_the_response_returns_it` (the health warning and the access line share the ID returned in `X-Request-ID`).
- C3: `test_a_well_formed_incoming_request_id_is_kept`, `test_a_missing_or_malformed_request_id_is_replaced` (empty, 65 characters, space, newline, quote, semicolon).
- C4: `test_sensitive_values_are_redacted_at_any_depth`; also `test_http_clients_do_not_log_request_urls`.
- C5: `test_one_access_line_per_request_without_the_query_string`; `test_uvicorn_access_lines_are_not_written`.
- C6: `tests/unit/test_settings.py::test_invalid_log_setting_names_the_variable`.
- C7, by hand: `make up`, then requests through `http://127.0.0.1:3000/api/health`. The first attempt showed uvicorn's own access lines next to ours, with `?q=private` in them: `--no-access-log` had been undone by `configure_logging`. Fixed as described under Approach. After the fix the API's log holds JSON lines only, one `request` line per request with `request_id`, path `/health`, status and duration, and no query string. A request sent with `X-Request-ID: wi002-check` came back with that header and that ID in its line.
- While testing C5, the test client's own `httpx2` logger wrote the full URL with its query string at INFO. At first HTTP client loggers were held at WARNING in production code; the review pointed out that no production HTTP client exists yet, so that went, and the test now checks the access line itself.

### Independent review

`change-reviewer`, with a security eye on redaction and request IDs: "ready after small fixes". Each finding checked against the code:

- **Exception text is not redacted** (real): SQLAlchemy errors print bound values. The engine now has `hide_parameters=True`; the module docstring says that redaction covers keys and `SecretStr`, not free text.
- **A 500 from an unhandled exception had no `X-Request-ID`** (real): fixed by WI-003's handler of last resort, which answers through the middleware; asserted in `tests/unit/test_problems.py`.
- **HTTP-client loggers quietened with no production client** (fair): removed, as above.
- **Three sensitive key words untested** (real): `test_values_under_sensitive_keys_are_redacted` now covers each.
- **`token_count` and `transcript_id` are hidden too** (trade-off): kept, since hiding too much is the safer error; the comment says how to name such fields.
- **`NT2W_LOG_LEVEL` did not reach uvicorn's loggers** (real): their level is now NOTSET; `test_the_configured_level_applies_to_uvicorn`.
- **The fixture restored only part of the logging state** (real): it now restores every logger it changes.
- **The unreachable address was both a constant and two literals** (real): one constant.
- Noted, not changed: console format prints strings raw (development only); a client may choose its own request ID (as the work item asks; it cannot forge a line).

After the fixes: Ruff clean, mypy "no issues found in 23 source files", pytest 45 passed (with WI-003's tests on the same branch).

## Follow-ups

- Done in WI-003: unhandled exceptions are logged inside the request's context by the handler of last resort, with the request ID.
