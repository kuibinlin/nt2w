# WI-002: The backend writes structured, redacted logs in which every line of a request carries its request ID

- **Status:** Ready
- **Milestone:** M1
- **Requirements:** §12 (operations, security), §17.8
- **Spec sections:** §12, §17.8, §18.1 (structlog)
- **Depends on:** WI-001

## Outcome

An operator reading `docker compose logs api` sees one JSON object per line, with a UTC timestamp, level, logger, event and the request's ID, and can follow one request from its access line to anything logged while handling it. Passwords, tokens, cookies, webhook URLs, email addresses, database addresses and transcript text never appear in a log line, even when code passes them by mistake.

## In scope

- Settings: `N2WATCH_LOG_LEVEL` (default `INFO`) and `N2WATCH_LOG_FORMAT` (`json` default, `console` for reading by eye), validated at start-up like the database address, and listed in `.env.example`.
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

structlog's standard-library integration: `structlog.stdlib.ProcessorFormatter` on the root handler, so that records from uvicorn and SQLAlchemy are formatted by the same chain as our own. `structlog.contextvars` carries the request ID. The middleware is plain ASGI-level Starlette middleware in `core/`, registered in `main.py`. The redaction processor is a pure function with its own unit tests. Uvicorn is started with `--no-access-log`, and the application configures logging in `create_app_from_environment`, before the first request.

## Steps

1. Pin structlog through `/dependency`.
2. Settings for level and format, with tests (C6).
3. `core/logging.py`: configuration and the redaction processor, with tests (C1, C4).
4. Request-ID middleware and access line, with tests (C2, C3, C5).
5. Wire into `main.py` and the Dockerfile command; `.env.example`; check the running stack (C7).

## Progress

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

## Follow-ups
