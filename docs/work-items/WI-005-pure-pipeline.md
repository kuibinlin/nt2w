# WI-005: Audio is split at quiet points and recognised text becomes timed segments, in integer milliseconds, without a model

- **Status:** Done
- **Milestone:** M3 (slice 1)
- **Requirements:** FR-09, FR-10 (segments in integer milliseconds)
- **Spec sections:** §6, §19.2, §19.3, §19.6, §19.7 (left open for slice 2), §19.11, §19.12, §19.13
- **Depends on:** WI-001 (walking skeleton) · no open decision

## Outcome

The transcription worker of a later slice has the pure core it needs: it can split a recording into chunks it may send to the models, place each model timestamp on the video's timeline in integer milliseconds, and turn a chunk's punctuated text and timed tokens into timed segments, failing closed when the two do not match. All of it is proven by unit tests with synthetic audio and hand-written tokens; no model, no YouTube, no database.

## In scope

- `backend/src/nt2w/transcription/`, a new feature package of pure code:
  - **chunking:** split 16 kHz mono samples into non-overlapping chunks of at most a given length, cut in the middle of the quietest 0.5 s in the last 10 s before the limit (§19.3); each chunk's start and end in samples and in milliseconds; a model timestamp in seconds from the chunk's start becomes milliseconds from the start of the audio, clamped to the chunk;
  - **reconciliation:** walk the punctuated text and the timed tokens together; a token spanning a symbol is split and its time shared inside its own start and end (§19.6 steps 1 and 2);
  - **segments:** group into sentence-like segments at `。？！?!`, time each from its first token's start to its last token's end, and check the order of the result (§19.6 steps 3 and 4).
- Dongle's tests for these parts (§19.12, "Chunking" and "Sentences"), ported and named for the criteria they prove.
- The import contract: `transcription` added to the features line.

## Out of scope

- English and mixed-language rules (§19.7): joining chunk texts with a space, the ASCII full-stop rule, the maximum segment length, per-chunk language. M3 slice 2, blocked by OD-17. The segment ending is one constant and one check in one place so that slice 2 changes it there.
- Decoding with FFmpeg, recognition, forced alignment, the chunk loop, the token budget, truncation, model loading and the chunk-length setting (60 s by default): M3 slice 4 (transcription worker). Dongle's "Decoding" and "Transcriber" tests go there.
- Download and checks before download: M3 slice 3. Storing segments and the derived full text: M3 slice 5.
- The degraded-result policy for an alignment error (FR-09, AC-23): M3 slice 4, with OD-18.

## Criteria and test plan

All unit tests, in `backend/tests/unit/transcription/`.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-25 | Symbols inside or between words (`COVID-19`, `35℃`, `1+1=2`, `3.5`) do not fail alignment; the text is kept exactly as recognised | unit | `test_reconciliation.py`: a token spanning a symbol is split and shares its time in whole milliseconds inside its bounds; `test_segments.py`: symbols between tokens are kept as text; each of the four examples, and a mixed-language one, gives segments whose text equals the recognised text |
| AC-26 | Chunks are no longer than the configured limit and cover the audio exactly, without gaps or overlaps; every shifted timestamp lies inside its chunk | unit | `test_chunking.py`: chunk lengths and coverage in samples and milliseconds; cut in a pause before the limit; a pause preferred to a gap between words; a pause long before the limit not used; silence cut as late as possible; timestamps before, inside and after a chunk land inside it, shifted by its start |
| AC-30 | Timed tokens that do not match the recognised text raise an alignment error and give no segments | unit | `test_reconciliation.py`: missing, extra and different tokens; speech with no tokens at all; the error gives positions, never transcript text, so it can be logged; `test_segments.py`: impossible segment times (see C1) |
| C1 | Times are integer milliseconds: every segment has `0 ≤ start_ms ≤ end_ms`, and segment starts never decrease; a violation is an alignment error (§19.6, FR-09). The check is on segments, as §19.6 says; token times inside a segment are not checked (see Follow-ups) | unit | `test_segments.py`: times on a normal transcript; whole milliseconds when a segment ends inside a token split at a symbol; a negative start, an end before its start, and a segment starting before the previous one raise |
| C2 | No written character is lost or reordered: the segments' texts, joined, hold every non-space character of the recognised text in order, including punctuation before the first token, opening punctuation after the last, and anything after an opening mark that starts a segment (`（）`, a space) | unit | `test_segments.py` (a deliberate difference from Dongle, which dropped or reordered these) |
| C3 | The package imports nothing from the web framework, the database, the queue or a model library | unit + lint | `test_purity.py`: importing the package in a fresh interpreter loads none of FastAPI, Starlette, SQLAlchemy, psycopg, Pydantic, Taskiq, Redis, PyTorch, transformers, numpy, MLX; import-linter's layers contract keeps it from other features and `main` |

Failure cases to test: hostile or malformed input (mismatched tokens, tokens out of order, a chunk limit too short to split).

## Approach

Port Dongle's `pipeline/transcribers/audio.py` (splitting only) and `pipeline/sentences.py`, with their tests, keeping their structure. Deliberate differences:

- **No numpy.** The spec does not list numpy for the backend, and the chunker needs only a running sum over the search window. It takes any `Sequence[float]` (an `array.array("f")`, a `memoryview` of FFmpeg's output, or a numpy array in the worker) and returns chunk boundaries as sample indices, not copies of the audio; the caller slices its own array. Pure Python costs tens of milliseconds per cut, small next to recognition.
- **Integer milliseconds from the first step.** A chunk knows its start and end in milliseconds. A model timestamp (seconds from the chunk's start) is converted once, `round(seconds × 1000)`, clamped to the chunk's length, then shifted by the chunk's start, so it cannot leave its chunk even after rounding. Tokens and segments carry `start_ms` and `end_ms`; the time of a token split around a symbol is shared in whole milliseconds.
- **Order checked after conversion** (§19.6): a segment with a negative start, an end before its start, or a start before the previous segment's start is an alignment error.
- **Names:** sentence → segment; the search window and the pause length are named constants, not parameters, because nothing varies them; the chunk limit stays a parameter (a setting in slice 4).
- **No written character is lost or reordered** (C2): Dongle dropped punctuation before the first token, opening punctuation after the last one, and whitespace after an opening mark that starts a segment, and moved other punctuation after such a mark into the previous segment (`你好。（）再见。` became `你好。）` and `（再见。`). Here the first goes with the first segment, the second with the last, and once an opening mark has started a segment everything after it stays with that segment.
- **Error messages give positions, not text:** Dongle quoted the transcript in its alignment errors; the worker will log them, and spec §17.8 keeps transcript text out of logs.
- `TranscriptionError`, the chunk loop and joining chunk texts stay in the worker (slice 4) and slice 2.

Source: Dongle at commit `677bf600c384a80807bd0f58f6280b08ff56d186` (2026-12-06).

## Steps

1. Work item and import contract.
2. Chunking: port the tests (failing), then the code. AC-26.
3. Reconciliation and segments: port the tests (failing), then the code; integer milliseconds and the order check. AC-25, AC-30, C1, C2.
4. Traceability, `make check`, evidence.

## Progress

2026-12-08: built, reviewed and checked; ready for the owner's review. Next: M3 slice 2 once OD-17 is decided, or slice 4.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (none added)
- [x] No secret, credential or transcript text in logs, fixtures or commits (test transcripts are synthetic)
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

Not verified: anything on real audio or real aligner output. The chunker and the reconciliation are proven on synthetic samples and hand-written tokens only; whether the real aligner's token times are always in order, and how often a cut falls inside a word in continuous speech (§19.3), are for slices 4 and 7.

## Evidence

All on 2026-12-08, on macOS (Apple Silicon), CPython 3.15.2.

- `make check` after the last change, exit 0: Ruff "23 files already formatted", "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken"; mypy strict "Success: no issues found in 23 source files"; ESLint and `tsc` clean; pytest "78 passed" (64 of them in `tests/unit/transcription/`, about 0.5 s); Vitest "11 passed".
- A trap met on the way: a mutation that kept the file's size, undone within the same second, left a stale `.pyc` that Python still trusted, and one test failed against the restored source. Clearing `__pycache__` fixed it; the result above is from a clean cache.

- **Ported from** Dongle at commit `677bf600c384a80807bd0f58f6280b08ff56d186`: `backend/src/dongle/pipeline/transcribers/audio.py` (`split_at_quiet_points`, `_quietest_point`; not `decode_audio`), `backend/src/dongle/pipeline/sentences.py` (all of it), and the clamp-and-shift of `_shift` in `backend/src/dongle/pipeline/transcribers/qwen_torch.py`. Tests from `backend/tests/unit/pipeline/test_transcriber_audio.py` (the "Splitting" tests) and `test_sentences.py` (all), plus the offset and "kept inside the chunk" cases of `test_qwen_torch.py` rewritten against `AudioChunk.timestamp_ms`. Every intended difference is listed under Approach.
- **Tests that fail without the behaviour** (each change undone after the run): Dongle's grouping restored (leading punctuation and trailing opening punctuation dropped) → the four punctuation cases of `test_c2_punctuation_and_spaces_dongle_dropped_are_kept` fail; the order check removed → the three `test_c1_timings_out_of_order_…` cases fail; `import sqlalchemy` added to `chunking.py` → `test_c3_…` fails with `'sqlalchemy' == ''`.
- **Cost of pure Python:** 10 minutes of synthetic 16 kHz audio split at 60 s in 0.124 s, about 12 ms per cut (from an `array("f")` and from a `memoryview` of its bytes, same chunks). A 2-hour video has about 120 cuts: under 2 s.
- `make criteria`: 30 of 33 criteria have no test naming them; AC-25, AC-26 and AC-30 are no longer listed.

### Independent review

`change-reviewer`, fresh context: "ready after small fixes". Every finding was checked against the code and handled:

- **Punctuation after an opening mark jumped into the previous segment** (`你好。（）再见。` → `你好。）`, `（再见。`; inherited from Dongle). Already fixed by keeping everything after a pending opening mark with it; two cases added to the C2 test, which fail on the old condition.
- **Token times inside a segment are not checked**, only segment times. Kept as §19.6 says, and the work item's wording narrowed to segments: Dongle ran on real videos without a token check, and a stricter check could fail videos on aligner output nobody has looked at. Follow-up for slice 4.
- **The "pause long before the limit" test could not fail** (the half-limit cap alone kept the pause out). The pause moved to 16–17 s; with a 15 s search window the test now fails.
- **Alignment errors quoted transcript text**, which the worker would log (spec §17.8). They now give token indices and character positions; a test checks that no transcript character reaches the message.
- **One condition decided three routes for an unspoken character.** Named `joins_next_segment`, with a comment.
- **`group_into_segments` was public with one caller.** Now private.

## Follow-ups

- **M3 slice 4 (transcription worker):** the chunk limit becomes a typed setting (60 s by default, spec §19.3); the worker decodes with FFmpeg, slices its own samples by `AudioChunk.start_sample`/`end_sample`, converts each aligner timestamp with `AudioChunk.timestamp_ms`, and maps `AlignmentError` to the degraded-result policy (OD-18). Dongle's "Decoding" and "Transcriber" tests go there. Look at real aligner output: if token times are always in order, add a token-level check (start ≥ 0, end ≥ start, starts never decreasing) to `check_order`.
- **M3 slice 2 (English and mixed-language, OD-17):** joining chunk texts and tokens, the ASCII full-stop rule (`SEGMENT_ENDINGS` in `segments.py` and the check in `_group_into_segments`), the maximum segment length.
