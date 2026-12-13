# Roadmap

The order in which the specification is built: the six milestones of section 14 of `docs/NT2W_Production_Spec_v0.5.md`, each cut into slices. A slice is a candidate work item, small enough to finish and verify in one or two sessions, ending in something that can be demonstrated or tested. A slice's detail lives in its work item.

**Status values:** Not started · Drafted (WI-NNN) · In progress · In review (WI-NNN) · Done.

- Milestones are done in order; a later milestone may start only for work that does not depend on an unfinished gate. Slices inside a milestone are in the recommended order.
- Slices are listed by name only. A slice gets a `WI-NNN` number and a file in `docs/work-items/` when it is drafted with `/work-item`; detail written months ahead goes stale.
- A slice blocked by an open decision (`docs/open-decisions.md`) cannot be marked Ready.
- Work that is not behaviour, such as a refactor the code has come to need, is added as a slice like any other.
- Update the Status column when a work item changes state. Nothing else here needs routine editing.

## M0 — Preparation (before any code)

| Slice | Notes | Status |
|---|---|---|
| Process documents, project rules, skills and review agents | This repository's `CLAUDE.md`, `.claude/` and `docs/` | Done |
| Owner decisions needed to scaffold | OD-02 (ASR loading route), OD-04 (Python and PostgreSQL versions), OD-07 (API conventions), OD-08 (visibility rule), and the frontend and structure choices OD-26 to OD-34. Taken on 2026-12-07; see `docs/open-decisions.md`, ADR-0001 and ADR-0002 | Done |

## M1 — Foundation

Goal: a deployable skeleton with accounts and access control, a page shell that later pages inherit, and fast feedback for whoever writes the code.

| # | Slice | Delivers | Blocked by | Status |
|---|---|---|---|---|
| 1 | Walking skeleton | `docker compose up` brings up web → API → PostgreSQL with one health check end to end and the one-shot migration job. No features. With it, the things that make every later slice faster: the package layout by feature (recorded as an ADR), pinned dependencies and the start of `docs/dependency-baseline.md`, formatter and linter configuration (see `docs/process/sdlc.md`, section 5), one check command, an install command that also sets `core.hooksPath` to `.githooks`, CI, and the Commands section of `CLAUDE.md`. Then the enforcement that only makes sense once tools exist: proof that the format-on-edit hook (`.claude/hooks/format-on-edit.sh`, already installed, idle until Ruff and Prettier are) now formats an edited file, allow rules for the check commands (owner approves), a secret scan, a CI job listing acceptance criteria that have no test, two or three import-boundary checks, and a pass over `.claude/rules/` to make their path patterns match the real layout | | Done (WI-001) |
| 2 | Configuration, secrets and structured logging | Typed settings, secrets outside git, JSON logs with request and job IDs, redaction (spec §17.8) | | Done (WI-002) |
| 3 | API conventions | Error format, pagination, ID handling, written once and tested; how the web application gets its wire types (spec §11). Errors and wire types in WI-003; the cursor helper and ID parsing are built with the first list endpoint and the first resource route (slices 5 and 6), since neither has a caller before then | | Done (WI-003) |
| 4 | Page shell and design tokens | Layout and navigation at phone and desktop widths, theme tokens for light and dark, type that reads well in English and Chinese, the shared states (loading, empty, error), a screenshot command and an automated accessibility check. The visual direction in `docs/ux/design-brief.md` is confirmed here | | Done (WI-004) |
| 5 | Accounts and sessions | First-administrator bootstrap, login and logout with the **Login page**, Argon2id hashes, opaque server-side sessions, CSRF (FR-01, spec §17.2) | | Done (WI-006) |
| 6 | Roles, account states and administration | Administrator and user roles; pending, active, rejected, suspended; registration flag and approval; audit events; the **Admin accounts page** (brief task T8) | | Done (WI-010) |
| 7 | Access rule and two-user test harness | The single rule "a user sees only what their active subscriptions allow" as one reusable filter, and a test fixture with two users that every later slice uses for cross-user tests (FR-02) | | Done (WI-018) |

Exit gate: the FR-01 checks in the "release-gate checks" table of `docs/traceability.md`; the skeleton deploys from a clean checkout; the page shell passes the accessibility check at both widths.

## M2 — Monitoring

Goal: channels are followed, videos are discovered once, and durable jobs exist for them.

| # | Slice | Delivers | Blocked by | Status |
|---|---|---|---|---|
| 1 | Queue reliability gate | Outbox → Redis stream → worker with lease, heartbeat and fencing token, proven on a job that does nothing: crash before and after commit, duplicate delivery, broker loss and replay (spec §17.3, §18.3). Done first because the Celery fallback would change every later slice | OD-05, OD-11 | Done (WI-008) |
| 2 | Channels and subscriptions | URL, handle and channel ID resolve to one canonical channel; per-user subscriptions; the **Channels page** with initial-sync status (FR-03; AC-01; brief task T3) | | Done (WI-009) |
| 3 | Discovery | RSS for recent uploads, yt-dlp enumeration for history, video upsert, Shorts and livestream policy, date precision (FR-06; AC-06) | OD-09, OD-10 | Done (WI-015) |
| 4 | Initial synchronisation | Three local calendar dates ending at run start (FR-04; AC-02, AC-03) | | Done (WI-015) |
| 5 | Scheduler | Singleton tick, schedules in PostgreSQL, watermark and catch-up; the **Schedule page** (FR-05; AC-05) | OD-06 (ADR-0015) | Done (WI-019) |
| 6 | Manual synchronisation | Date and range requests, run ID and status, limits; manual sync and run progress on the Schedule page (FR-06; AC-04; brief task T7) | | Done (WI-019) |

Exit gate: AC-01 to AC-06; the queue and scheduler gate checks in `docs/traceability.md`.

## M3 — AI pipeline

Goal: a discovered video becomes an aligned transcript and a summary, once.

| # | Slice | Delivers | Blocked by | Status |
|---|---|---|---|---|
| 1 | Port the pure pipeline from Dongle | Chunking at quiet points, text and token reconciliation, sentence grouping, with their tests, in integer milliseconds. Needs no model (spec §19.3, §19.6, §19.12; AC-25, AC-26, AC-30) | | Done (WI-005) |
| 2 | English and mixed-language rules | Chunk joining, full-stop rule, maximum segment length, per-chunk language (spec §19.7; AC-27, AC-28) | OD-17 | Done (WI-007) |
| 3 | Download stage | Checks before download, error classes, job folder, clean-up (spec §19.8) | OD-15 (ADR-0007) | Done (WI-011) |
| 4 | Transcription worker | Models loaded once, heartbeat during inference, SIGTERM release, truncation flag, alignment failure handling (FR-09; AC-10, AC-23, AC-29, AC-31) | OD-01, OD-03, OD-14, OD-18 | Done (WI-014) |
| 5 | Transcript storage | Canonical segments, derived full text, atomic replacement (FR-10; AC-11) | OD-16 | Done (WI-013) |
| 6 | Summary stage | Local model through the OpenAI-compatible API, chunk and consolidate, variant key, transcript treated as untrusted text (FR-11; AC-08) | OD-12, OD-13 | Done (WI-012) |
| 7 | Pipeline end to end | Stage chaining through the queue, idempotent repeats (AC-07), evaluation on real English and Mandarin videos (AC-09), first benchmark | OD-01 | Done (WI-017): chaining, repeats and containers built; AC-09 checked by hand in English (2026-12-08) and Mandarin (2026-12-11); the benchmark in WI-034 |

Exit gate: AC-07 to AC-11, AC-23, AC-25 to AC-31.

## M4 — Library and search

| # | Slice | Delivers | Blocked by | Status |
|---|---|---|---|---|
| 1 | Feed and video details | The **Feed**, **Videos** and **Video details** pages: Summary / Full transcript / Timestamped transcript, with processing state shown where the content is (spec §11; brief tasks T1, T4, T5) | | Done (WI-018) |
| 2 | Playback links | Lead-in, clamp to zero; the **Settings page** with timezone and lead-in (FR-14; AC-16, AC-17) | | Done (WI-021) |
| 3 | Literal search | Case-insensitive substring, escaping, normalisation (FR-12; AC-12, AC-13, AC-15) | OD-19 | Done (WI-020) |
| 4 | Cross-segment search | Joined text with an offset-to-segment map (FR-12; AC-14) | | Done (WI-020) |
| 5 | Results | The **Search page**: authorisation inside the query, grouping, ordering, pagination, safe highlighting, filters (FR-13; AC-18; brief task T2) | OD-20 | Done (WI-020) |
| 6 | Search performance | `pg_trgm` indexes, query plans on a representative corpus, short-query bounds (spec §17.6) | | Done (WI-020) |

Exit gate: AC-12 to AC-18.

## M5 — Notifications

| # | Slice | Delivers | Blocked by | Status |
|---|---|---|---|---|
| 1 | Destinations | Telegram, Google Chat, Slack; encrypted credentials; host restrictions against SSRF; test message; the **Notifications page** (FR-15; AC-24; brief task T6) | OD-21 (ADR-0012) | Done (WI-016) |
| 2 | Deliveries | One record per user, video and destination; independent retry; eligibility re-checked before sending (FR-16; AC-19, AC-20, AC-22) | | Done (WI-022) |
| 3 | Message format and history policy | The message as a piece of interface (brief task T9): what and why in the first two lines, the link to the video's NT2W page when an address is configured (AC-32), length limits, splitting, notifications for initial and historical syncs | OD-22 (ADR-0018) | Done (WI-022) |

Exit gate: AC-19, AC-20, AC-22, AC-24, AC-32; the webhook SSRF gate check.

## M6 — Release readiness

| # | Slice | Delivers | Blocked by | Status |
|---|---|---|---|---|
| 1 | Restart and recovery | Everything persists across restarts; interrupted jobs resume (AC-21) | | Done (WI-025) |
| 2 | Operations | The **Admin jobs page** (jobs and failures), metrics endpoint, alerts, log rotation (spec §17.8); alerts in the app, sent to administrators (ADR-0021) | | Done (WI-026) |
| 3 | Backup and restore | Automated dumps, key backup, a rehearsed restore, migration rollback notes | | Done (WI-027) |
| 4 | Security pass | Full IDOR, CSRF, SSRF and role tests; dependency and image scans; SBOM | | Done (WI-028) |
| 4a | Experience pass | Every key task in `docs/ux/design-brief.md` walked at phone and desktop widths; keyboard and screen-reader pass on search and forms; open severity 3 and 4 findings cleared; three to five people watched using it | | Done (WI-032); watching people, with `docs/ux/usability-session.md`, remains |
| 5 | Load and benchmark | 100 accounts and 5,000 subscriptions on synthetic data; ASR, summary, search and queue measurements; SLOs set from them | OD-01, OD-24 | Done (WI-030): the load on synthetic data. Done (WI-034): the benchmark on the owner's Mac (ADR-0025) and the SLOs, confirmed by the owner |
| 6 | Retention and limits | Purge of unreferenced content by an administrator (ADR-0019), quotas and per-client rate limits as settings (ADR-0020) | | Done (WI-029) |
| 7 | Release documents | Setup guide, version manifest, third-party notices, licence review (NT2W is AGPL-3.0, ADR-0022) | | Done (WI-031) |
| 8 | Native transcription worker | The worker run outside Docker on a Mac, on every core or its GPU (`mps`), against the stack in Docker (spec §19.10) | | Done (WI-023) |
| 9 | Native summary model | Ollama run outside Docker on a Mac, on its GPU, started and stopped with the stack | | Done (WI-024) |
| 10 | NVIDIA GPU | The transcription image built with PyTorch's CUDA build, and the transcription worker and Ollama given the host's NVIDIA GPU, by one Compose file (ADR-0026) | | Done (WI-035) |
| 11 | Closing | The owner's last decisions recorded (SLOs, the speech model's size, the default summary model, ADR-0027); the exit gate checked | | Done (WI-036) |
| 12 | Chat message polish | The title before the channel, the length, an age line for older videos, a pointer to NT2W without a link, Chinese overviews without stray spaces (UX-075 to 078, UX-100) | | Done (WI-033) |
| 13 | Notifications page polish | UX-018, 021, 022, 071, 073, 074, 102, handed on by WI-032 | | Done (WI-037) |
| 16 | Videos by date | The Videos page filtered by publication dates, reached from a channel's name on Channels and from a check of past dates that links to the videos it found (UX-099); split out of slice 14 and done before it (the owner, 2026-12-13) | | Done (WI-038) |
| 14 | Schedule page polish | UX-054, 057, 070, 099, handed on by WI-032; UX-099 went to WI-038; the owner dropped a custom calendar on 2026-12-13 | | In review (WI-041): UX-054, the cheaper UX-057, UX-070 |
| 15 | Channels and Admin polish | UX-008, 098, 101, handed on by WI-032; UX-103 joins it | | Done (WI-039): UX-098, 101 and 103, and the follow limit refusing a resume; UX-008 waits for people to be watched using NT2W |
| 17 | A check of several channels | A check of past dates for some of the channels a person follows, not only one or all; changes FR-06 (the owner, 2026-12-13) | | Dropped for now (the owner, 2026-12-13): watching people use NT2W comes first |
| 18 | Feed polish | UX-093, UX-094 (owner's plan of 2026-12-13) | | Done (WI-040) |

Exit gate: every row of `docs/traceability.md` has evidence; no Open decision remains that the first release needs.
