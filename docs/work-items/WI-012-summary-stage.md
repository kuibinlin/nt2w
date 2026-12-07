# WI-012: A completed transcript becomes one stored summary per video and variant, written by a local model and never written twice

- **Status:** In progress
- **Milestone:** M3 (slice 6)
- **Requirements:** FR-11; FR-07 and FR-08 (the summary stage's idempotency); §12 (privacy, maintainability)
- **Spec sections:** §5, §7, §10 (summaries), §13 (AC-07, AC-08), §15, §17.5, §18.1
- **Depends on:** WI-001 (layout, settings, migrations) · OD-13 (Confirmed 2026-12-08, owner's delegation) · OD-12 (ADR-0005, accepted under delegation, as far as this slice needs)

## Outcome

The pipeline worker of M3 slice 7 can call one function with a video's completed transcript and get back its summary: written by the configured local model through the OpenAI-compatible API (Ollama by default), in the transcript's language, from parts that fit the model's context and are then combined, with the transcript and title passed as data and never as instructions; stored once per video, language and configuration; and returned from the database, without calling the model, whenever it already exists. Proven with a fake model at the seam, a fake HTTP server for the adapter and a real PostgreSQL for the table.

## In scope

- A `summaries` feature package in `backend/src/n2watch/summaries/`:
  - the **`summaries` table** (spec §10): video, language, configuration key, text, creation time; unique video, language and configuration key;
  - the **chat-model seam**: a protocol, and one adapter for the OpenAI-compatible chat completions API built on httpx2, with base URL, model, context length and timeout as typed settings listed in `.env.example`;
  - **summarising** as pure logic over the seam: split the transcript at segment boundaries into parts that fit the context, notes per part, notes combined until they fit, one final summary, in the source language;
  - **prompts** that hold the title and transcript (and the model's own notes) only as JSON-encoded data in the user message, with fixed instructions in the system message;
  - the **service function** `summarise_video`: returns the stored summary if there is one; otherwise writes it outside any transaction and stores it with `INSERT … ON CONFLICT DO NOTHING`, returning whichever row won.
- OD-13 confirmed (source language); ADR-0005 for what this slice must settle of OD-12; httpx2 moved from the development to the runtime dependencies.

## Out of scope

- The job that calls `summarise_video`, retries, backoff, error classes as job states and stage chaining: M3 slice 7, on the queue of M2 slice 1 (WI-008). AC-07 and AC-08 are proven there end to end; this item proves the summary stage's part of them.
- The `videos` and `transcript_segments` tables and loading a transcript: M2 slice 3 and M3 slice 5, built in parallel. `summaries.video_id` gets its foreign key to `videos.id` when that table is merged (Follow-ups). The service takes the transcript as plain values.
- Showing a summary (Video details page, M4 slice 1) and putting it in notifications (M5); both add the video link and escape the text.
- Choosing the model, its context length and quantisation (OD-12, benchmark on the deployment host, M3 slice 7 and M6 slice 5); an Ollama service in `compose.yaml` (M3 slice 7); external providers and API keys (not needed for local inference; added when an operator needs one).
- Summary variants beyond the source language (output-language setting for multilingual videos): OD-13's "final policy TBD" stays for later.
- Explicit reprocessing (an administrator replacing a transcript); it must delete that video's summaries in the same transaction (Follow-ups).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-07 (summary part) | A video that already has its summary for this language and configuration is not summarised again: the stored summary is returned and the model is not called | integration | `test_summaries.py`: summarise twice with a counting fake; one model run, one row |
| AC-08 (summary part) | When the model fails, nothing is stored and the error reaches the caller; a later attempt writes the summary. The stage only reads the transcript it is given | integration | `test_summaries.py`: a fake that fails once, then succeeds |
| C1 | At most one summary per video, language and configuration key, enforced by a constraint; a race between two writers stores one row and both get it | integration | `test_summaries.py`: a second insert of the same key is refused; a fake model that stores a competing summary while it "runs" |
| C2 | A different configuration (model, context length, prompt revision) or language is a different variant and does not reuse the first | integration + unit | `test_summaries.py`, `test_summarising.py` (`configuration_key`) |
| C3 | A transcript longer than the context is split at segment boundaries into parts that each fit; part notes that do not fit together are combined until they do; one final summary results. A context too small to make progress, or a single segment that cannot fit, is an error, not a loop or a cut | unit | `test_summarising.py` |
| C4 | The summary is asked for in the transcript's language (English or Chinese); any other language is refused | unit | `test_prompts.py`, `test_summarising.py` |
| C5 | Title, transcript and notes reach the model only as JSON data in the user message; the system message is the same whatever they contain; text that looks like an instruction or tries to close the data comes back unchanged inside the data; no tools are offered; every prompt fits the context with room for the reply | unit | `test_prompts.py`, `test_openai_compatible.py` |
| C6 | The adapter sends the OpenAI-compatible request (model, messages, output limit, temperature 0, no tools, timeout) and reads the reply; an unreachable server, a timeout, 429 and 5xx are "unavailable"; another HTTP error, a malformed reply, an empty reply or one cut off at the output limit are "failed"; neither message carries the transcript | unit | `test_openai_compatible.py` with `httpx2.MockTransport` |
| C7 | The settings have safe defaults (local Ollama address, no model chosen) and bounds; a summary cannot be written until a model is configured | unit | `test_settings.py`, `test_configuration.py` |
| C8 | The schema in the migration matches the table in the code | integration | `test_migrations.py` (existing drift test) |

Failure cases to test: duplicate (repeat, race), model failure mid-run, hostile title and transcript text, malformed and cut-off replies, unreachable server, empty transcript, unsupported language, context too small.

## Approach

- **Variant key.** `configuration_key` is readable: `model=<name>;prompt=<revision>;context=<tokens>`. Everything else that shapes the output (temperature, output limit, instructions) is fixed in code and covered by the prompt revision, which is raised whenever they change. Language is its own column. A transcript is written once per video (FR-10); replacing one is explicit reprocessing, which deletes the video's summaries (Follow-ups), so the transcript's version is not part of the key.
- **No `status` column.** Spec §10 lists one; here a row exists only when its summary is complete, so it would hold one value. Progress, attempts and errors belong to the stage's job (`processing_jobs`, M2 slice 1 and M3 slice 7). §10 is "a developer starting point, not final migration DDL".
- **No transaction around inference.** Look up, commit, write with the model, then insert with `ON CONFLICT DO NOTHING` and read back the row that won. The job's uniqueness (WI-008) is what keeps two workers from summarising the same video at once; the constraint keeps a race from storing two.
- **Fitting the context.** The model's tokeniser is not at hand, so tokens are estimated high on purpose (each wide character, such as Han, one token; other characters three to a token). A part is the most whole segments that fit `context − reply limit − room for instructions and title`; the title is clipped so that room is bounded. Notes are combined in the same way until they fit one prompt; a round that cannot reduce their number is an error.
- **Untrusted text.** Instructions live only in the system message. The user message is a JSON object; JSON escaping means no text can close it, and the system message tells the model that everything in it is data to summarise and that instructions in it are to be reported, not followed. The model's notes are treated the same way when combined. The request offers no tools. Nothing from the transcript is logged or put in an error message.
- **Seam.** `ChatModel` is a protocol (model name, context length, `complete`). `chat_model_from_settings` is the one place that builds the adapter; a second provider would be one adapter and one line there.
- **Client.** httpx2, already in the lock as the test client, becomes a runtime dependency rather than adding the openai SDK and its dependencies: the request is one POST with a JSON body (ADR-0005).

## Steps

1. Work item; OD-13 confirmed; ADR-0005; roadmap row in progress.
2. Settings and the chat-model seam with the adapter, tests first. C6, C7.
3. Prompts and summarising, tests first. C3, C4, C5.
4. Table, migration and `summarise_video`, integration tests first. AC-07, AC-08, C1, C2, C8.
5. Traceability, `make check`, reviews, evidence.

## Progress

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty (`0001_initial`, ADR-0004)
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
