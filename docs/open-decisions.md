# Open decisions

Decisions the specification leaves open (marked TBD, proposed, recommended or "pending" in `N2Watch_Production_Spec_v0.5.md`). Work that depends on an open decision must not start until the owner has decided it.

**How a decision is closed**

- A row marked **Proposed** already has a default in the specification (or, for OD-26 onwards, in the project's rules). When the owner accepts it, the row becomes **Confirmed** with the date. Nothing else is needed; the specification's wording is refreshed the next time it is revised.
- A row marked **Open**, or a Proposed default the owner wants to change, has real alternatives: the owner decides → an ADR records it (`/adr`) → the row becomes **Decided (ADR-NNNN)** → the specification is updated if it said otherwise (`/spec-change`).
- This file is the authority on whether something is decided. Do not delete rows.

**Status values:** Open · Proposed · Confirmed (date) · Decided (ADR-NNNN) · Deferred (not needed for the first release).

"Needed before" names the milestone (section 14 of the spec) whose work the decision blocks.

| ID | Decision | Spec's current position | Spec refs | Needed before | Status |
|---|---|---|---|---|---|
| OD-01 | Deployment host: hardware, OS, GPU count and VRAM | Not chosen. Throughput cannot be promised until measured on it | §2, §16, §17.9 | M3 (benchmark), M6 | Open |
| OD-02 | ASR loading route: `qwen-asr` package on Python 3.12 in a separate environment, or transformers-native on the backend's Python | Transformers-native, in the separate `asr/` environment. Proven by Dongle on CPU and Apple Silicon only | §16, §18.4, §19.10 | M1 (decides whether the repository has a separate ASR environment) | Decided (ADR-0001) |
| OD-03 | Qwen3-ASR model size: 0.6B or 1.7B | Benchmark both on the target hardware, in English and Mandarin | §2, §17.5, §19.10 | M3 | Decided (ADR-0008), default only: a setting, 0.6B by default (2026-12-08, under the owner's delegation; confirm at hand-over). The benchmark is still to run (M3 slice 7) |
| OD-04 | Application Python version (3.15.2, fallback 3.14.10) and PostgreSQL version (19.0, fallback 18.7) | Candidates; pick the newest that passes the compatibility gate | §18 | M1 | Confirmed (2026-12-07) |
| OD-05 | Queue: Taskiq + taskiq-redis RedisStreamBroker + Redis 8 | Recommended; confirm after compatibility and fault-injection tests. Celery is the fallback | §2, §16, §17.3, §18.3 | M2 | Confirmed (2026-12-08, owner's delegation; evidence WI-008) |
| OD-06 | Scheduler: APScheduler 3.x singleton with schedules in PostgreSQL | Recommended; confirm after integration test | §2, §17.4 | M2 | Proposed |
| OD-07 | API conventions: pagination style, error response format, ID types in URLs | Cursor pagination, RFC 9457 problem details, random UUIDs and YouTube IDs | §11 | M1 | Decided (ADR-0002) |
| OD-08 | Visibility rule: a user sees processed videos from their active subscriptions only | Proposed for the first release | FR-02 | M1 (authorisation model), M4 | Confirmed (2026-12-07) |
| OD-09 | Shorts and livestream policy: exclude Shorts, skip live and upcoming, include finished recordings | Proposed defaults; Shorts configurable | FR-06, §19.8 | M2 | Confirmed (2026-12-08, under the owner's delegation; confirm at hand-over). Live: the download stage refuses live, upcoming and `post_live` videos and takes finished recordings (WI-011). Shorts: discovery leaves them out unless `N2WATCH_DISCOVERY_INCLUDE_SHORTS` is on, and skips what its source marks upcoming, live or not yet recorded (WI-015). The RSS feed marks nothing, so a scheduled stream it lists is queued; the processing stage must retry "not yet available" later (follow-up for M3 slice 7) |
| OD-10 | Date-only publication metadata: how boundary ambiguity is handled in sync windows | Flag date-only precision; rule not written | FR-06 | M2 | Decided (ADR-0011, accepted under delegation, 2026-12-08; owner to confirm) |
| OD-11 | Retry and backoff numbers per stage (attempts, delays, lease and reclaim timeouts) | "Bounded"; no numbers | FR-05, FR-08, §17.3, §18.3 | M2 | Decided (ADR-0005) |
| OD-12 | Ollama summary model, context length and quantisation | Configurable; not chosen; licence to verify | §2, §17.5, §18.4 | M3 | Open. ADR-0006 (accepted under delegation, 2026-12-08; owner to confirm) makes them operator settings with no default model; the choice itself waits for the benchmark (M3 slice 7) |
| OD-13 | Summary language and variants (source language by default; multilingual videos) | Proposed: source language; final policy TBD | FR-11 | M3 | Confirmed (2026-12-08, under the owner's delegation; confirm at hand-over): source language, built in WI-012; an output-language setting for multilingual videos is still to decide |
| OD-14 | Degraded result when timestamp alignment fails: fail the video, or show a marked text-only transcript | TBD. Dongle fails the video | FR-09, §19.11 | M3 | Decided (ADR-0008): fail at once, no text-only transcript (2026-12-08, under the owner's delegation; confirm at hand-over) |
| OD-15 | Videos YouTube labels as neither English nor Mandarin: skip before download, or attempt | Skip before download when the label is present and is neither English nor Chinese; a missing label never skips | §16, §19.8 | M3 | Decided (ADR-0007), accepted under the owner's delegation on 2026-12-08; confirm at hand-over |
| OD-16 | Keep each segment's timed tokens (JSONB) | Proposed | FR-10, §10, §19.6 | M3 | Confirmed (2026-12-08, under the owner's delegation; confirm at hand-over); built in WI-013 |
| OD-17 | English and mixed-language segment rules (full stop, chunk joining, maximum segment length of 30 s) | Proposed; never run. Must be validated on real audio | §19.7 | M3 | Confirmed (2026-12-08, owner's delegation); built in WI-007, validation on real audio in M3 slice 7 |
| OD-18 | CUDA build of the transcription image | Needed for GPU hosts; never built | §16, §19.10 | M3 (if OD-01 chooses a GPU host) | Open |
| OD-19 | Search normalisation: Unicode NFC, internal whitespace kept literal, CJK joining rule | Proposed | FR-12, §17.6 | M4 | Proposed |
| OD-20 | Search also covers titles and summaries (video-level results) | Proposed | FR-13 | M4 | Proposed |
| OD-21 | Notification library: Apprise 2.x, or native HTTP adapters | Recommended; verify the three integrations | §2, §17.7 | M5 | Decided (ADR-0012, accepted under delegation, 2026-12-08; owner to confirm): native adapters on httpx2 |
| OD-22 | Notifications for initial and historical syncs | Proposed: initial yes, historical no, configurable | FR-16, §17.7 | M5 | Proposed |
| OD-23 | Retention and deletion of shared content no user references any longer | TBD | FR-02, §16 | M6 | Open |
| OD-24 | Rate limits, backfill ceilings, per-user quotas and measurable SLOs | Set after benchmarking | §11, §12, §16, §17.8 | M6 (some limits in M2) | Open. A per-username sign-in limit exists (WI-006); per-client limits are still to set |
| OD-25 | Project licence and commercial distribution (Redis AGPLv3, FFmpeg build, model weights) | Review before any public release | §16, §18.5 | M6 | Open |
| OD-26 | Phone-width pages: every key task works at phone width | Not stated; the spec excludes a mobile application only. The design brief proposes yes | §15, design brief | M1 (page shell) | Confirmed (2026-12-07) |
| OD-27 | How the web application gets its request and response types: generated from the API's OpenAPI schema (which tool), or written by hand | Generated from the OpenAPI schema, so the two sides cannot drift. The tool is chosen through `/dependency` in the API conventions slice | §17.1 | M1 (API conventions) | Confirmed (2026-12-07); tool: openapi-typescript (WI-003) |
| OD-28 | Frontend libraries: TanStack Query, React Hook Form, Zod, Lucide | Recommended | §17.1, §18.1 | M1 (page shell) | Confirmed (2026-12-07); React Hook Form and Zod in use from WI-006, TanStack Query from WI-009 (the Channels page) |
| OD-29 | Interface language: English only for the first release, with English and Chinese content | Not stated. English only is suggested | §9, §11 | M1 (page shell) | Confirmed (2026-12-07) |
| OD-30 | Visual direction: theme, accent colour, density, fonts, light and dark | Calm neutral: neutral shadcn/ui theme, light and dark following the system, one restrained accent, system fonts with a Chinese fallback; navigation as in the design brief. May be revisited when the first real page exists | design brief | M1 (page shell) | Confirmed (2026-12-07) |
| OD-31 | Accessibility target: WCAG 2.2 level AA as the floor | Not in the specification; the project's interface rules assume it | `.claude/rules/ui-ux.md` | M1 (page shell) | Confirmed (2026-12-07) |
| OD-32 | Formatting and lint baseline: Ruff (format and lint) and mypy strict for Python; ESLint with typescript-eslint, react-hooks and jsx-a11y, and Prettier with the Tailwind plugin for TypeScript | The spec names Ruff, mypy and ESLint; the formatter for TypeScript and the rule sets are proposed in `docs/process/sdlc.md` | §17.8, §18.1 | M1 (skeleton) | Confirmed (2026-12-07) |
| OD-33 | Package layout: by feature in both backend and web, with thin routes | Spec section 18.2 gives the top level only; the project's rules propose by-feature | §18.2, `.claude/rules/` | M1 (skeleton) | Confirmed (2026-12-07); folders in ADR-0003 |
| OD-34 | The notification message also links to the video's page in N2Watch, using a configured public address of the instance | Not stated; FR-16 lists the original YouTube link only. Suggested: include the link when the address is configured, omit it otherwise | FR-16, §17.7, design brief | M5 | Confirmed (2026-12-07) |
| OD-35 | Download as a queued job of its own, or inside the job that transcribes | §17.3 and §18.3 list a separate download queue, but FR-07 and §19.9 delete the job's folder when the job ends and §19.10 passes no audio between containers, so a download job's audio would be gone before transcription. WI-011 built the stage as a block the transcribing job runs its work inside (download and transcription in one job); a separate queue would need a hand-over of audio between jobs | FR-07, §17.3, §18.3, §19.9, §19.10 | M3 (transcription worker, pipeline end to end) | Decided (ADR-0008): download inside the transcription job, kind `process_video` (2026-12-08, coordinator under the owner's delegation: download inside the transcription job; confirm at hand-over) |

## Adding a decision

Add a row with the next `OD-` number when implementation uncovers a question the specification does not answer and the answer would change behaviour, data, a dependency or a security property. Smaller choices (a variable name, a private helper) are not decisions; make them and move on.
