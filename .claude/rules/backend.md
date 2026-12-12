---
paths:
  - "backend/**"
  - "asr-env/**"
---

# Backend rules (FastAPI, SQLAlchemy, workers)

Spec: sections 11, 12, 17.1, 17.2. General style is in `code-style.md`; this file is what is specific to the backend.

## Shape

- **By feature.** One package per feature (accounts, channels, sync, pipeline, search, notifications, …), each holding its routes, request and response schemas, tables and service functions. A small shared core holds settings, the database session, security and logging. The exact layout is set by the walking-skeleton work item.
- **Three thin layers, no more by default:**
  - a **route** parses the request, calls one service function and shapes the response;
  - a **service function** holds the rules, including authorisation, and uses the SQLAlchemy session directly;
  - **adapters** wrap the outside world (YouTube, speech models, the LLM, chat platforms) and return our own types.
- Service functions take explicit arguments (session, user, inputs) and never import FastAPI, so that routes and workers call the same code and cannot disagree.
- No repository layer, unit-of-work wrapper, event bus or dependency-injection container unless a work item shows the need. `Depends` is for the HTTP edge: session, current user, "this resource exists and is yours".
- A protocol is defined where there are two implementations or a test needs a fake: the transcriber, the chat model, the notifier, the clock.
- Pure logic (alignment, date windows, URL building, search normalisation) imports nothing from the web, the database or the queue.

## Configuration and seams

- **One settings module** in the shared core: every setting typed, with a default where one is safe, validated when the process starts. A missing or invalid value stops start-up with a message that names the variable. Nothing else reads `os.environ`.
- Every setting appears in `.env.example`, commented out with its default, and one line saying what it does; only secrets have placeholders (uncommented, because they have no default). Its default is the same in the settings module, `compose.yaml` and `.env.example`: `tests/unit/repository/test_env_defaults.py` checks it. Secrets are typed as secrets.
- Settings reach code as arguments or through `Depends`, so a test builds the settings it needs and patches nothing.
- **One place lists the variants** of each seam (transcriber backends, summary providers, notifiers): a mapping from the configured name to the adapter. Adding a platform is a new adapter file, one entry there, and its tests; the code that sends a notification does not change.
- A feature's routes, schemas and tables are its own. Another feature that needs its data calls its service functions.

## Authorisation (FR-01, FR-02)

- Every service function that returns or changes data takes the authenticated user and applies the access rule in the database query, including counts, search results, job status and notification settings. Hiding something in the page is not access control.
- The user's identity comes from the session only, never from a request field.
- A request for something that exists but is not the user's gets the same answer as something that does not exist.
- Each new route, query or job ships with a test in which a second user tries to reach the first user's data.

## Database

- SQLAlchemy 2 typed style: `Mapped[...]` and `mapped_column()`, nullability from `| None`.
- One session per request or task; never share a session between concurrent tasks. No transaction held open around inference, downloads or HTTP calls.
- Timestamps are timezone-aware UTC. Durations and offsets in transcripts are integer milliseconds.
- Uniqueness is enforced by constraints, not by "check then insert".
- Schema changes go through a migration (see the migrations rule).

## Input, output, secrets

- External processes are started with an argument list, never through a shell, and never with user text in the command.
- A YouTube link becomes a validated video or channel ID at the boundary; only IDs travel further (spec §19.2, §19.8).
- Transcript, title and summary text is untrusted: data in prompts, escaped text in responses, never instructions and never raw HTML.
- Secrets come from settings, are typed as secrets, and are never logged, returned or written to fixtures. Logs carry request, run, job and video IDs; they do not carry passwords, tokens, webhook URLs, email addresses or transcript text (spec §17.8).

## Python specifics

- Type hints on everything; the type checker runs in strict mode. Pydantic models at the HTTP boundary, plain typed objects inside.
- `async` for the API; workers may be synchronous around blocking model calls where that is simpler.
- No bare `except`; `except Exception` only at an isolation point (a worker's job loop, a request handler of last resort) that logs and reports.
