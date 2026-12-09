# WI-013: A video's transcript is stored as ordered, timed segments with its readable full text, replaced whole or not at all

- **Status:** Done
- **Milestone:** M3 (slice 5)
- **Requirements:** FR-10 (one canonical transcript, two representations), FR-09 (integer milliseconds, valid and stable order), FR-08 (a partial transcript is never complete)
- **Spec sections:** §5 (FR-07, FR-08), §6 (FR-09, FR-10), §8 (FR-12, what search will need), §10 (`videos`, `transcript_segments`), §17.3 (results commit with the job), §17.5, §17.6, §19.6
- **Depends on:** WI-005 and WI-007 (the segments being stored) · OD-16 (Confirmed 2026-12-08, owner's delegation)

## Outcome

The transcription worker of slice 4 can hand over what the pipeline made for a video (its segments with their timed tokens, its language, the truncated flag and the model names) and have it stored in one step: the ordered segments in integer milliseconds and the readable full text derived from them, committed together with the worker's own job update or not at all. Storing a transcript again replaces the old one wholly; storing the same one again changes nothing. The pipeline and, later, the Video details page can read a transcript back with its segments in order.

## In scope

- A feature package `backend/src/nt2w/videos/`:
  - **tables:** the `videos` columns this slice needs, named as §10 names them (`id`, `youtube_video_id`, `language`, `full_transcript`, `transcript_status`, `transcript_truncated`, `asr_model`, `aligner_model`, `created_at`, `updated_at`), and `transcript_segments` (`id`, `video_id`, `segment_index`, `start_ms`, `end_ms`, `text`, `tokens` as JSONB per OD-16); constraints: unique YouTube video ID, unique (video, segment index), `segment_index ≥ 0`, `start_ms ≥ 0`, `end_ms ≥ start_ms`, tokens a JSON array, the status one of its values;
  - **transcripts:** `store_transcript`, which replaces a video's transcript in the caller's transaction, and `read_transcript` and `read_full_transcript`, which read it back.
- The migration (`0001_initial.py`, ADR-0004) and `all_tables.py`.
- OD-16 confirmed under the owner's delegation.

## Out of scope

- The rest of the `videos` columns (`channel_id`, `title`, `youtube_url`, `published_at`, `publication_date`, `publication_precision`, `duration_seconds`) and the video upsert: M2 slice 3 (discovery), which adds them beside these. `channel_id` needs the `channels` table of M2 slice 2 (WI-009).
- Calling `store_transcript` from a worker, with the job's completion and the next stage's outbox event in the same transaction: M3 slice 4 (transcription worker). Recording an alignment failure or a degraded text-only result (OD-14, AC-23) and the truncated flag's display (AC-29): slice 4 and M6 slice 2.
- Removing summaries made from the old segments when a transcript is replaced by a different one (spec §19.6): the summaries table is M3 slice 6 (WI-012). See Follow-ups.
- Access control: the readers here take no user, because the pipeline acts for no one. A route that shows a transcript (M4 slice 1) must read it through the access rule of M1 slice 7, in the same query.
- Search, the normalised searchable text and its offset map: M4 slices 3 and 4.

## Criteria and test plan

All integration tests against PostgreSQL, in `backend/tests/integration/test_transcripts.py`, written before the code.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-11 | The readable transcript and the aligned segments hold the same spoken text, and making it needs no further recognition | integration | Recognised text (English, Mandarin, mixed, with symbols) is built into segments by the pure pipeline and stored; the stored full text equals the recognised text with only WI-007's joining spaces added (a space where Mandarin meets English), and equals the stored segments' texts joined by `join_texts`; no other character is added, lost or changed. `store_transcript` takes no recogniser: the full text comes from the segments alone |
| C1 | A transcript is replaced wholly or not at all: a replacement leaves no old segment and replaces the full text, language, flag and model names with it; a failure midway, inside the store or later in the caller's transaction, leaves the old transcript whole; another transaction sees the old transcript until the commit, then the new one; a change committed while a transcript is being read does not mix into what is read; a first transcript that fails leaves the video pending with no segments (FR-08, FR-10) | integration | Replace 3 segments with 2; a new row is refused (a NUL byte) after the old ones were deleted; the caller fails after the store; a second connection reads during an uncommitted replacement; another connection commits right after the reader's first statement |
| C2 | Impossible times are refused: a negative start, an end before its start, or a segment starting before the one ahead of it raises `AlignmentError` before anything is written, and the database itself refuses such rows, a repeated segment index, a negative index, tokens that are not a list and an unknown status. A segment that starts inside the previous one but not before its start is kept (see Approach) | integration | Each case through `store_transcript`, old transcript intact; each row case inserted directly with SQL, bypassing the code |
| C3 | Storing the same transcript again changes nothing; what is read back is what was stored: segments in order, text exactly as recognised, tokens, language, flag and model names | integration | Store twice; the segment rows and the video's `updated_at` are unchanged; read equals stored |
| C4 | Two writers of one video at once do not fail or mix: the second waits for the first, then replaces it wholly, or writes nothing if it brings the same transcript | integration | The second store is started while the first is uncommitted and waits on its lock; after both commit the second transcript is stored whole; with the same transcript, the first writer's rows are kept |
| C5 | A transcript for a video that does not exist is refused, and nothing is written | integration | `VideoNotFound` |
| C6 | The schema in the migration and the tables in the code agree in tables, columns, types, indexes, unique and foreign keys; the check constraints are proven on the migrated database only | integration | The existing drift test, `test_migrations.py` (Alembic does not compare check constraints); C2's database test names each check constraint it expects |

Failure cases to test: crash or failure in the middle of a replacement · duplicate (the same transcript twice, two writers at once) · bad input (negative, inverted and out-of-order times, rows that bypass the code).

## Approach

- **Where the transcript lives follows §10.** A video's language, full text, status, truncated flag and model names are columns of `videos`; its segments are rows of `transcript_segments`, unique on `(video_id, segment_index)`. There is no separate `transcripts` table: §10 has none, and a video has one transcript. The unique key is also the index that reads segments in order and that search will join on (§8's example query).
- **`videos` holds only the columns this slice needs**, with §10's names, so that discovery adds the others beside them and the merge with WI-009 and discovery is mechanical. The status has two values for now, `pending` and `complete`; slice 4 adds the failure and degraded states it decides (OD-14).
- **In the caller's transaction.** `store_transcript` does not commit. Spec §17.3 says a stage's result commits with the job's completion and the next stage's outbox event, after the worker's fencing check; the queue gate (WI-008) writes jobs the same way. The function first locks the video's row, so that two writers of one video take turns (C4), then deletes the old segments, inserts the new ones and updates the video, all in that transaction. A partial transcript can therefore never be committed, nor marked complete (FR-08).
- **The same transcript again is a no-op.** Under the lock it reads what is stored and compares; if equal, it writes nothing. This keeps a repeated or duplicated result from counting as a new transcript, which matters once a replacement also removes the summaries of the old one (§19.6): an identical repeat must not cost a summary run.
- **One timing rule, in one place.** The pipeline's order check (`check_order` in `transcription/segments.py`, made public for this) runs again before anything is written: nonnegative starts, no end before its start, starts that never decrease (§19.6, FR-09). Per-row rules are also check constraints, so a row written by any other code is refused too. A segment that starts inside the previous one (an overlap in time with starts still in order) is kept: §19.6 and FR-09 state the rule as starts never decreasing, and refusing overlaps would fail videos on aligner output nobody has seen yet (WI-005 follow-up on token times; M3 slice 7). Wrong order is refused; overlap is recorded here as accepted.
- **The full text is `join_texts` over the segments' texts, in order** (WI-007), stored exactly as joined: no normalisation, which is search's business (OD-19). Because the rule is deterministic, M4 can rebuild the offset of every segment in the full text by replaying the same join, which is the offset map FR-12 needs; this slice stores nothing more for it.
- **Tokens are JSONB**, a list of `{"text", "start_ms", "end_ms"}` per segment (OD-16), read only with their segment.
- **`transcription` becomes a layer below the features** in the import contract, beside nothing that touches the database: it is pure logic that transcript storage needs now, and the transcription worker and search (FR-12's joining) need later. The alternative, an ignore for each imported module, would need one per module and per feature. Its purity test still forbids it from importing the database, the web or the queue.
- The readers take no user (see Out of scope). `read_transcript` returns `None` for a video whose transcript is not complete, so no reader can see a partial one, and reads the video's columns and its segments in one statement, so that a replacement committing meanwhile cannot give it a mix of two transcripts.
- ADR-0003 says a feature imports no other feature's modules but its `service.py`; it is amended (2026-12-08, under delegation) for pure shared layers such as `transcription`.

## Steps

1. Work item; OD-16 confirmed; roadmap row in progress.
2. Failure-case tests first (they fail: nothing to import).
3. Tables, migration and the import contract; then `store_transcript` and the readers. AC-11, C1–C6.
4. Traceability, `make check`, review, evidence.

## Progress

2026-12-08: built, merged with m1-integration (WI-008), reviewed and checked; ready for the owner's review. Next: M3 slice 4 calls `store_transcript` from the worker.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] A schema change is in the migration and builds from empty (`0001_initial`, ADR-0004)
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-08, on macOS (Apple Silicon), CPython 3.15.2, PostgreSQL from the compose image through Testcontainers.

- `make check` after the last code change (after merging m1-integration with WI-008), exit 0: Ruff "69 files already formatted", "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken"; mypy strict "Success: no issues found in 69 source files"; ESLint and `tsc` clean; pytest "320 passed" (26 in `tests/integration/test_transcripts.py`); Vitest "50 passed"; API types up to date.
- **Failure tests first:** `test_transcripts.py` was written before the code and failed at collection (`ModuleNotFoundError: No module named 'nt2w.videos'`). The review's findings got tests before or with their fixes; each was run against the code without the fix and failed (below).
- **Tests that fail without the behaviour** (each change applied alone with a clean bytecode cache, then undone): no row lock → C4 fails (the second writer hits the unique key); no no-op for the same transcript → C3 and the identical-writers C4 test fail; no order check in the store → the 3 C2 cases fail; a commit midway through the store → 23 fail; full text glued with `''.join` → 4 fail; segments read in reverse → 13 fail; the reader's video row and segments read in two statements → the commit-while-reading C1 test fails.
- `make criteria`: 27 of 33 criteria have no test naming them; AC-11 is no longer listed.
- Not verified: anything with the real worker, the job's fencing check or the outbox in the same transaction (M3 slice 4); real recognised text (M3 slice 7); performance of the compare-under-lock on long transcripts (it reads one transcript, a few thousand rows at most).

### Independent review

`change-reviewer`, fresh context: "ready after small fixes". Every finding was checked against the code:

- **The import-layer change contradicted ADR-0003.** ADR-0003 amended (pure shared layers below the features; the transcription worker is a feature, not part of `transcription`).
- **C6 claimed more than the drift test proves** (Alembic does not compare check constraints). C6 narrowed to what is proven; the C2 database test names each expected constraint, so a constraint missing from the migration fails there. A metadata-to-`pg_constraint` comparison was not added: it would duplicate C2 for these tables.
- **AC-11's wording disagreed with the mixed-language case**, where `join_texts` adds a space between Mandarin and English. Criterion reworded.
- **"The database refuses" a NUL byte**: reworded to say PostgreSQL text cannot hold one; the test catches `DBAPIError`, whichever side raises it.
- **OD-16 Confirmed, the specification still says "proposed"** (§6, §10). Left as the register's rule says: the specification's wording is refreshed when it is next revised, as for OD-17.

`reliability-reviewer`, fresh context: the write path is sound (all or nothing, writers take turns, an identical repeat writes nothing). Findings:

- **`read_transcript` read the video row and the segments in two statements**, so a replacement committing between them could give the old language with the new segments. Fixed: one statement (an outer join). Test: `test_c1_a_change_committed_while_a_transcript_is_read_does_not_mix_into_it`, which commits a change from another connection right after the reader's first statement; it fails on the two-statement reader.
- **No test for two writers of the same transcript at once.** Added: `test_c4_two_writers_of_the_same_transcript_at_once_store_it_once`.
- **A transcript has no version, so a summary cannot be tied to the transcript it was made from**: a summary of T1 finished after T2 was stored would be kept for T2. Real, and latent until summaries and reprocessing exist; not built here, since it changes the summary stage's key (spec §17.3: "input/configuration version") and WI-012 is building that stage in parallel. Recorded under Follow-ups.
- **`store_transcript` replaces any different complete transcript**, so a second normal transcription job that got past the queue's guard would swap a complete transcript. Low; the queue's one-active-job-per-key index and the worker's idempotent start (§19.9) are the guards. Recorded under Follow-ups for slice 4.
- **Lock order** (job row, then video row) to be kept the same wherever both are locked: recorded for slice 4.

## Follow-ups

- **M3 slice 6 (summaries, WI-012) and slice 4:** when a transcript is replaced by a different one, the summaries made from the old segments are removed in the same transaction (spec §19.6). `store_transcript` is the place; it already writes nothing for an identical repeat. Removal alone leaves a window: a summary run that read the old transcript can finish after the replacement. Give the transcript a revision that rises on each different replacement, carry it in the summary job and row (spec §17.3, "input/configuration version"), and insert a summary only while its revision is still current, under the video's row lock.
- **M3 slice 4 (transcription worker):** call `store_transcript` after the fencing check, in the transaction that completes the job and writes the next stage's outbox event; lock the job row before the video row everywhere both are locked. The normal path should store only while the transcript is not yet complete (checked under the lock), keeping replacement of a complete transcript for an explicit reprocess (FR-08: reprocessing is an administrative action).
- **M2 slice 3 (discovery):** add the rest of the `videos` columns of §10 beside these, with `channel_id` referencing `channels`; the test helper that adds a video in `test_transcripts.py` then needs a channel.
- **M4 slice 1 (Video details):** read the transcript through the access rule (M1 slice 7) in the query; `read_transcript` is for the pipeline.
- **M4 slice 4 (cross-segment search):** build the offset map by replaying `join_texts` over the stored segments.
