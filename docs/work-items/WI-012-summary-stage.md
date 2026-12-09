# WI-012: A completed transcript becomes one stored summary per video and variant, written by a local model and never written twice

- **Status:** Done
- **Milestone:** M3 (slice 6)
- **Requirements:** FR-11; FR-07 and FR-08 (the summary stage's idempotency); §12 (privacy, maintainability)
- **Spec sections:** §5, §7, §10 (summaries), §13 (AC-07, AC-08), §15, §17.5, §18.1
- **Depends on:** WI-001 (layout, settings, migrations), WI-008 (job service conventions), WI-013 (`videos` table) · OD-13 (Confirmed 2026-12-08, owner's delegation) · OD-12 (ADR-0006, accepted under delegation, as far as this slice needs)

## Outcome

The summary job of M3 slice 7 can take a video's completed transcript and get its summary: written by the configured local model through the OpenAI-compatible API (Ollama by default), in the transcript's language, from parts that fit the model's context and are then combined, with the transcript and title passed as data and never as instructions; stored once per video, language and configuration (model, prompt revision, context and transcript); and found in the database, without calling the model, whenever it already exists. Proven with a fake model at the seam, a fake HTTP server for the adapter and a real PostgreSQL for the table.

## In scope

- A `summaries` feature package in `backend/src/nt2w/summaries/`:
  - the **`summaries` table** (spec §10): video (foreign key to `videos.id`), language, configuration key, text, creation time; unique video, language and configuration key;
  - the **chat-model seam** (`chat_model.py`): a protocol and three error classes, and one adapter for the OpenAI-compatible chat completions API built on httpx2 (`openai_compatible.py`), with base URL, model, context length and timeout as typed settings listed in `.env.example`;
  - **summarising** (`summarising.py`) as logic over the seam: split the transcript at segment boundaries into parts that fit the context, notes per part, notes combined until they fit, one final summary, in the source language; the configuration key;
  - **prompts** (`prompts.py`) that hold the title and transcript (and the model's own notes) only as JSON-encoded data in the user message, with fixed instructions in the system message;
  - the **service** (`service.py`), in three steps that work in the caller's transaction and never commit, like `nt2w.jobs.service` and `nt2w.videos.transcripts`: `find_summary`, `write_summary` (outside any transaction), `store_summary` (`INSERT … ON CONFLICT DO NOTHING`, returning whichever row is stored); plus `chat_model_from_settings`, the one place the provider is chosen.
- OD-13 confirmed (source language); ADR-0006 for what this slice must settle of OD-12 and of the summary key; httpx2 moved from the development to the runtime dependencies.

## Out of scope

- The summary job: claiming, lease, retries and backoff by error class, and committing `store_summary` with `complete_job` and the next stage's outbox event: M3 slice 7 (stage chaining). AC-07 and AC-08 are proven there end to end; this item proves the summary stage's part of them.
- Discovery's columns of `videos` and loading a transcript for the stage (`nt2w.videos.transcripts.read_transcript`): M2 slice 3 and M3 slice 7.
- Showing a summary (Video details page, M4 slice 1) and putting it in notifications (M5); both add the video link and must escape the text and bound its length (it is model output steered by untrusted text).
- Choosing the model, its context length and quantisation (OD-12, benchmark on the deployment host, M3 slice 7 and M6 slice 5); an Ollama service in `compose.yaml` (M3 slice 7); external providers and API keys (not needed for local inference).
- Summary variants beyond the source language (an output-language setting for multilingual videos): OD-13's "final policy TBD" stays for later.

## Criteria and test plan

Unit tests are in `backend/tests/unit/summaries/` and `backend/tests/unit/test_settings.py`; integration tests in `backend/tests/integration/test_summaries.py`.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-07 (summary part) | A video that already has its summary for this language and configuration is not summarised again: the stored summary is found and the model is not called | integration | `test_ac07_a_summarised_video_is_not_summarised_again`: two runs, one model call, one row |
| AC-08 (summary part) | When the model fails, nothing is stored and the error reaches the caller; a later attempt writes the summary from the given transcript, with no other stage involved | integration | `test_ac08_a_failed_summary_stores_nothing_and_a_retry_writes_it` |
| C1 | At most one summary per video, language and configuration key, enforced by a constraint; a race stores one row and both writers get it; a summary stored in a transaction that rolls back (a lost lease) is not kept; a summary belongs to an existing video and is deleted with it | integration | `test_c1_…`: duplicate insert refused, check constraints, a competing writer while the model "runs", a rolled-back store, the foreign key |
| C2 | Another model, context length, prompt revision, language or transcript is another variant and does not reuse the first | integration + unit | `test_c2_another_configuration_or_language_is_another_variant`, `test_c2_a_summary_of_a_replaced_transcript_is_not_reused`, `test_c2_the_configuration_key_names_the_model_prompt_context_and_transcript` |
| C3 | A transcript longer than the context is split at segment boundaries into parts that each fit; notes that do not fit together are combined until they do; one final summary results. A context too small to make progress, a segment that cannot fit, an empty transcript: an error, not a loop, a cut or a model call | unit + integration | `test_summarising.py` `test_c3_…`; `test_c3_a_transcript_that_cannot_be_summarised_stores_nothing` |
| C4 | The summary is asked for in the transcript's language (English or Chinese); any other language is refused | unit | `test_c4_the_summary_is_asked_for_in_the_transcripts_language`, `test_c4_a_language_with_no_summary_is_refused` |
| C5 | Title, transcript and notes reach the model only as JSON data in the user message; the system message is the same whatever they contain; text that looks like an instruction or tries to close the data comes back unchanged inside the data; no tools are offered; every prompt fits the context with room for the reply | unit | `test_prompts.py` (five hostile texts, English and Chinese); `test_c6_sends_one_chat_completion_request_without_tools` |
| C6 | The adapter sends the OpenAI-compatible request (model, messages, output limit, temperature 0, no tools, no stream, timeouts) and reads the reply. Unreachable, timed out, 408, 429, 5xx: unavailable. 401, 403, 404: not ready (a kind of unavailable). Another HTTP error, a redirect, a malformed, undecodable, empty or cut-off reply: failed. No message quotes the prompt or the reply | unit | `test_openai_compatible.py` with `httpx2.MockTransport` |
| C7 | The settings have safe defaults (local Ollama address, no model chosen) and bounds; no chat model is built until a model is configured | unit | `test_settings.py` (`test_summary_settings_…`, `test_invalid_summary_setting_…`), `test_chat_model_from_settings.py` |
| C8 | The schema in the migration matches the table in the code | integration | `test_migrations.py` (existing drift test) |

## Approach

- **Variant key.** `configuration_key` is readable: `model=<name>;prompt=<revision>;context=<tokens>;transcript=<16 hex digits of the SHA-256 of the segment texts>`. The digest is §17.5's "transcript version": a summary of a transcript that was since replaced, even one stored late by a worker that lost its job, never matches the new transcript. Everything else that shapes the output (temperature, output limit, splitting constants, instructions) is fixed in code and covered by `PROMPT_REVISION`, whose comment lists them. Language is its own column (ADR-0006).
- **No `status` column.** Spec §10 lists one; a row here exists only when its summary is complete, so it would hold one value. Progress, attempts and errors belong to the job (`processing_jobs`, WI-008). Recorded in ADR-0006.
- **The caller owns the transactions.** `find_summary` and `store_summary` never commit, so the summary job reads in a short transaction, runs `write_summary` outside any, and stores the summary in the transaction that also completes its job under the lease (fencing) and writes the next stage's event (§17.3). A worker that lost its lease rolls back, and its summary with it. The job's uniqueness (WI-008) keeps two workers from summarising one video at once; the constraint keeps a race from storing two. Each step returns a frozen `StoredSummary`, not an ORM object, so the session's expiry settings do not matter.
- **Fitting the context.** The model's tokeniser is not at hand, so tokens are estimated high on purpose (each wide character, such as Han, one token; other characters three to a token). A part is the most whole segments that fit `context − reply limit − room for instructions and title`; the title is clipped so that room is bounded. Notes are combined in the same way until they fit one prompt; a round that cannot reduce their number is an error. The context setting's minimum, 8192, keeps several notes to a prompt.
- **Untrusted text.** Instructions live only in the system message. The user message is a JSON object; JSON escaping means no text can close it, and the system message tells the model that what it holds is data to summarise and that instructions in it are to be reported, not followed. The model's notes are treated the same way when combined. The request offers no tools, ignores proxy settings from the environment and follows no redirect. Nothing from the transcript is logged or put in an error message.
- **Seam.** `ChatModel` is a protocol (model name, context length, `complete`). `chat_model_from_settings` is the one place that builds the adapter; a second provider would be one adapter and one line there. Errors: `ChatModelUnavailable` (retry later), its subclass `ChatModelNotReady` (the operator must act; Ollama answers 404 until a model is pulled), `ChatModelFailed` (retrying unchanged will not help), and `SummaryImpossible` (this transcript and configuration cannot make a summary).
- **Client.** httpx2, already in the lock as the test client, becomes a runtime dependency rather than adding the openai SDK and its dependencies: the request is one POST with a JSON body (ADR-0006).

## Steps

1. Work item; OD-13 confirmed; ADR-0006; roadmap row in progress.
2. Settings and the chat-model seam with the adapter, with tests. C6, C7.
3. Prompts and summarising, with tests. C3, C4, C5.
4. Table, migration and the service, with integration tests. AC-07, AC-08, C1, C2, C8.
5. Traceability, `make check`, reviews, fixes, merges of m1-integration (WI-008, WI-013), evidence.

## Progress

2026-12-08: built, reviewed, merged with m1-integration (WI-008 and WI-013) and checked; ready for the owner's review. Next: M3 slice 7 wires the three steps into a summary job.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria (the summary stage's part of AC-07 and AC-08)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (httpx2 moved from development to runtime, same version, no new package)
- [x] No secret, credential or transcript text in logs, fixtures or commits (test transcripts are synthetic)
- [x] A schema change is in the migration and builds from empty (`0001_initial`, ADR-0004)
- [x] Specification, ADRs, open decisions and code agree (the departures from §10 and §17.5 are recorded in ADR-0006, which outranks the specification)
- [x] Independent review done; findings handled
- [x] What was not verified is stated

Not verified: anything against a real model or a real Ollama. No model was run or downloaded (the owner's rule for this machine). The token estimate has not been compared with any real tokeniser; whether prompts fit the context, whether replies stay under 1024 tokens, how faithful the summaries are, and whether the model resists instructions in the transcript all wait for the chosen model (OD-12, M3 slice 7). No model weight licence was checked.

## Evidence

All on 2026-12-08, on macOS (Apple Silicon), CPython 3.15.2.

- `make check` after the last change, exit 0: Ruff "81 files already formatted", "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken."; mypy strict "Success: no issues found in 81 source files"; pytest "397 passed"; Vitest "50 passed"; API types up to date.
- New tests: 31 unit tests in `backend/tests/unit/summaries/` (59 cases with parameters), 2 in `test_settings.py`, 11 integration tests in `test_summaries.py`.
- `make criteria`: 25 of 33 criteria have no test naming them; AC-07 and AC-08 are no longer listed.
- **Tests that fail without the behaviour:** mutations applied one at a time and restored from git or a copy: no `ON CONFLICT DO NOTHING` (the race test fails); no lookup before writing (the AC-07 test fails); no transcript digest in the key (the key test and the replaced-transcript test fail); the title put into the system message (6 prompt tests fail). With the "cannot reduce the notes" check removed, the too-small-context test does not finish: the loop it guards does not end.
- Built with tests alongside each step, not strictly test-first: a pipeline stage, not one of CLAUDE.md's risky areas.

### Independent review

All three reviewers ran in a fresh context, on the range from `5db83ea`. Each finding was checked against the code.

- **`change-reviewer`:** "ready after small fixes".
  - Follow-ups section empty. Filled in below.
  - Departures from §10 (`status`) and §17.5 (transcript version, configurable prompt revision) recorded only in the work item. Recorded in ADR-0006. The transcript version is now in the key (see the reliability findings).
  - The `PROMPT_REVISION` comment did not list temperature or the splitting constants. It now lists everything it covers.
  - Request errors other than transport errors escaped the seam. Now `ChatModelFailed`; test `test_c6_a_reply_that_cannot_be_decoded_has_failed`.
  - The `split_into_parts` docstring was wrong for notes. Corrected: the allowance covers the list separators.
  - Misleading log line after a lost race. Now "summary stored".
  - Wrong test file named for C7. Corrected.
- **`security-reviewer`:** no findings. Prompt separation, the adapter (no tools, no auth header, `trust_env=False`, no redirects), error texts, logging and settings were found sound.
  - Suggested a test that a redirect is not followed. Added: `test_c6_a_redirect_is_not_followed`.
  - Suggested a test that proxy settings are ignored. Not added: a `MockTransport` already disables environment proxies in httpx2, so the test would need a real socket and a proxy. `trust_env=False` stays, with its comment.
  - Noted that a hostile transcript can still steer the summary text (links, chat markup). Accepted for this slice; escaping and length limits are a follow-up for M4 and M5.
- **`reliability-reviewer`:** findings.
  - (1) `summarise_video` committed in its own unfenced transaction, so the job could not commit the summary with its fenced completion and next-stage event. Fixed: split into `find_summary`, `write_summary` and `store_summary`, which never commit, matching WI-008 and WI-013. Test: `test_c1_a_summary_stored_in_a_transaction_that_rolls_back_is_not_kept`.
  - (2) A stale summary stored late after a transcript replacement would be reused for good. Fixed: the transcript's digest is in the key (also asked for by the coordinator after WI-013's review). Test: `test_c2_a_summary_of_a_replaced_transcript_is_not_reused`.
  - (3) 404, 401, 403 and 408 were permanent failures, so a model not yet pulled would fail every video. Fixed: 408 is unavailable; 401, 403 and 404 are `ChatModelNotReady`, a subclass of unavailable.
  - (4) Unclassified request errors. Fixed, as for the change review.
  - (5) Returning an ORM object depended on `expire_on_commit=False`. Fixed: a frozen `StoredSummary`. The integration tests now use default sessions.
  - Notes for slice 7, not defects: the stage has no overall deadline; the race test is sequential (overlapping uncommitted inserts rely on PostgreSQL semantics); changing the context setting makes existing summaries non-matching. These are listed under Follow-ups.
- **Merges:** m1-integration was merged twice (WI-008, then WI-013). Conflicts in shared files were resolved by keeping both sides. `uv.lock` was re-locked with `uv lock`. The summary ADR was renumbered from 0005 (taken by WI-008) to 0006. `summaries.video_id` now references `videos.id` with `ON DELETE CASCADE`, tested by `test_c1_a_summary_belongs_to_a_video_and_goes_with_it`.

## Follow-ups

- **M3 slice 7 (stage chaining):**
  - The summary job runs `find_summary` → `write_summary` → (`complete_job` + `store_summary` + next-stage event) in one transaction.
  - Classify retries: `ChatModelNotReady` waits and alerts rather than failing each video; `ChatModelFailed` and `SummaryImpossible` fail for good and are visible to administrators.
  - Pass the `NT2W_SUMMARY_*` variables to the worker in `compose.yaml`, and add an Ollama service (an architecture change: ADR).
  - Decide whether "required summary exists" means the current key only, since changing the model or context makes every stored summary a non-match.
  - Consider an overall deadline for the stage: a long transcript can need a dozen replies of up to 600 s each.
  - Import-linter: the pipeline feature may import `summaries.service` only, so it needs an ignore for `summaries.chat_model` to catch the error classes, or the service re-exports them.
- **OD-12, M3 slice 7:** choose the model, context length and quantisation from measurements; pin the tag and digest; check the weight licence; check the token estimate against its tokeniser; avoid a "thinking" output mode.
- **M4 slice 1 and M5:** escape the summary text and bound its length where it is shown or sent. It is model output steered by untrusted text: links, `<!channel>` and Markdown are possible.
- **Settings placement:** the summary settings sit on `Settings`, which the API also loads; `JobSettings` (WI-008) holds settings for the processes that run jobs. Move them there when slice 7 builds the summary job, if that reads better.
- **Retention (OD-23):** summaries of replaced transcripts stay as rows until deleted.
