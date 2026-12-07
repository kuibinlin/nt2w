# WI-005: Audio is split at quiet points and recognised text becomes timed segments, in integer milliseconds, without a model

- **Status:** In progress
- **Milestone:** M3 (slice 1)
- **Requirements:** FR-09, FR-10 (segments in integer milliseconds)
- **Spec sections:** §6, §19.2, §19.3, §19.6, §19.7 (left open for slice 2), §19.11, §19.12, §19.13
- **Depends on:** WI-001 (walking skeleton) · no open decision

## Outcome

The transcription worker of a later slice has the pure core it needs: it can split a recording into chunks it may send to the models, place each model timestamp on the video's timeline in integer milliseconds, and turn a chunk's punctuated text and timed tokens into timed segments, failing closed when the two do not match. All of it is proven by unit tests with synthetic audio and hand-written tokens; no model, no YouTube, no database.

## In scope

- `backend/src/n2watch/transcription/`, a new feature package of pure code:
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
| AC-25 | Symbols inside or between words (`COVID-19`, `35℃`, `1+1=2`, `3.5`) do not fail alignment; the text is kept exactly as recognised | unit | `test_segments.py`: a token spanning a symbol is split and shares its time; symbols between tokens are kept as text; each of the four examples gives segments whose text equals the recognised text |
| AC-26 | Chunks are no longer than the configured limit and cover the audio exactly, without gaps or overlaps; every shifted timestamp lies inside its chunk | unit | `test_chunking.py`: chunk lengths and coverage in samples and milliseconds; cut in a pause before the limit; a pause preferred to a gap between words; a pause long before the limit not used; silence cut as late as possible; timestamps before, inside and after a chunk land inside it, shifted by its start |
| AC-30 | Timed tokens that do not match the recognised text raise an alignment error and give no segments | unit | `test_segments.py`: missing, extra and different tokens; speech with no tokens at all; tokens whose times run backwards |
| C1 | Times are integer milliseconds: every segment has `0 ≤ start_ms ≤ end_ms`, and segment starts never decrease; a violation is an alignment error (§19.6, FR-09) | unit | `test_segments.py`: types and order on a normal transcript; a token ending before it starts, and a token starting before the previous segment, raise |
| C2 | No written character is lost: the segments' texts, joined, hold every non-space character of the recognised text, including punctuation before the first token and opening punctuation after the last | unit | `test_segments.py` (a deliberate difference from Dongle, which dropped both) |
| C3 | The package imports nothing from the web framework, the database, the queue or a model library | lint | import-linter's layers contract (`make lint`), and the package imports only the standard library |

Failure cases to test: hostile or malformed input (mismatched tokens, tokens out of order, a chunk limit too short to split).

## Approach

Port Dongle's `pipeline/transcribers/audio.py` (splitting only) and `pipeline/sentences.py`, with their tests, keeping their structure. Deliberate differences:

- **No numpy.** The spec does not list numpy for the backend, and the chunker needs only a running sum over the search window. It takes any `Sequence[float]` (an `array.array("f")`, a `memoryview` of FFmpeg's output, or a numpy array in the worker) and returns chunk boundaries as sample indices, not copies of the audio; the caller slices its own array. Pure Python costs tens of milliseconds per cut, small next to recognition.
- **Integer milliseconds from the first step.** A chunk knows its start and end in milliseconds. A model timestamp (seconds from the chunk's start) is converted once, `round(seconds × 1000)`, clamped to the chunk's length, then shifted by the chunk's start, so it cannot leave its chunk even after rounding. Tokens and segments carry `start_ms` and `end_ms`; the time of a token split around a symbol is shared in whole milliseconds.
- **Order checked after conversion** (§19.6): a segment with a negative start, an end before its start, or a start before the previous segment's start is an alignment error.
- **Names:** sentence → segment; the search window and the pause length are named constants, not parameters, because nothing varies them; the chunk limit stays a parameter (a setting in slice 4).
- **No written character is lost** (C2): Dongle dropped punctuation before the first token and opening punctuation after the last one; here the first is kept with the first segment and the second with the last.
- `TranscriptionError`, the chunk loop and joining chunk texts stay in the worker (slice 4) and slice 2.

Source: Dongle at commit `677bf600c384a80807bd0f58f6280b08ff56d186` (2026-12-06).

## Steps

1. Work item and import contract.
2. Chunking: port the tests (failing), then the code. AC-26.
3. Reconciliation and segments: port the tests (failing), then the code; integer milliseconds and the order check. AC-25, AC-30, C1, C2.
4. Traceability, `make check`, evidence.

## Progress

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
