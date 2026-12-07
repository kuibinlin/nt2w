# WI-007: English and mixed-language transcripts become sentence-like segments, joined across chunks and never longer than the maximum

- **Status:** In progress
- **Milestone:** M3 (slice 2)
- **Requirements:** FR-09 (sentence-like segments, English and Mandarin, mixed language), FR-10, FR-12 (the joining rule)
- **Spec sections:** §6, §8 (FR-12 joining), §19.2 step 7, §19.6, §19.7, §19.12
- **Depends on:** WI-005 (pure pipeline) · OD-17 (Confirmed 2026-12-08, owner's delegation)

## Outcome

The transcription worker of slice 4 can hand the pure pipeline what the models returned for each chunk and get back sentence-like segments for English, Mandarin and mixed videos, plus the video's language: chunk texts are joined without gluing English words or spacing Mandarin, an English full stop ends a segment but a decimal point or a dot in an address does not, and no segment runs longer than the maximum unless it is a single written word. All of it is proven by unit tests with hand-written text and tokens; none of it has met real audio yet.

## In scope

- In `backend/src/n2watch/transcription/`:
  - **joining:** one rule for joining pieces of transcript text, for chunk texts now and for search (FR-12) and the readable transcript (FR-10) later: one space between two pieces unless both sides are Han characters or CJK punctuation, or a space is already there (§19.7);
  - **segments:** the ASCII full stop ends a segment only before whitespace, closing punctuation or the end of the text; a segment longer than the maximum (30 s by default) is cut at the comma nearest its middle, else at the largest gap between tokens, nearest the middle on a tie, using real token times (§19.7);
  - **chunk transcripts:** what the models return for each chunk (text, the recogniser's language name, tokens on the recording's timeline), joined into segments; the video's language as the one covering the most audio with speech, as a code (`en`, `zh`) (§19.7).
- OD-17 confirmed under the owner's delegation.

## Out of scope

- Calling the recogniser with no language and passing each chunk's detected language to the aligner, and the max-segment-length setting itself: M3 slice 4 (transcription worker), which gives `max_segment_ms` from a typed setting whose default is `DEFAULT_MAX_SEGMENT_MS`.
- Validating these rules on real English and mixed-language audio, as OD-17 requires before release: M3 slice 7 (AC-09).
- An exception list for abbreviations (`Dr. Smith` is cut after `Dr.`): §19.7 accepts the early cut, since search finds phrases across segments (FR-12). Added later only if real transcripts need it.
- Storing the language and segments, deriving the readable full text: M3 slice 5. Search: M4.

## Criteria and test plan

All unit tests, in `backend/tests/unit/transcription/`.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-27 | A chunk boundary between two English words does not glue them; none between two Mandarin characters gets a space | unit | `test_joining.py`: English, Mandarin, CJK punctuation, mixed boundaries, a space already there, empty chunk texts; `test_chunk_transcripts.py`: segments built across a boundary between English words, between Han characters, and after an English full stop followed by Mandarin |
| AC-28 | In English text with decimals and abbreviations the period in `3.5` does not end a segment; segments are sentence-like and none exceeds the maximum length | unit | `test_segments.py`: a full stop before whitespace, closing punctuation or the end ends a segment; one before a digit, a letter or a comma does not (`3.5`, `example.com`, `U.S.A`, `etc.,`); abbreviations before a space are cut early, as accepted; mixed Chinese and English; a long segment is cut at the comma nearest the middle, else the largest gap, nearest the middle on a tie; repeated cuts until every part is within the maximum; a segment exactly at the maximum is not cut |
| C1 | A long segment is cut only between written words, and each part's times are its own tokens' times: never inside `3.5`, `1,000` or `COVID-19`; a single written word longer than the maximum is kept whole, because cutting it would need an invented time | unit | `test_segments.py` |
| C2 | No written character is lost or reordered by the new rules (WI-005 C2 still holds): joined, the segments' texts hold every non-space character of the recognised text, in order; opening marks go with the part that follows a cut | unit | `test_segments.py`, `test_chunk_transcripts.py` |
| C3 | An ASCII quote after whitespace opens the next segment; one right after an ending mark closes the segment before (`He left. "Stop," she said.`) | unit | `test_segments.py` |
| C4 | The video's language is the one covering the most audio with speech, as `en` or `zh`; silent chunks do not count; a language other than English or Mandarin is unknown (`None`), and so is a video without speech; on a tie the language heard first wins | unit | `test_chunk_transcripts.py` |
| C5 | The package still imports nothing from the web framework, the database, the queue or a model library (WI-005 C3) | unit + lint | `test_purity.py`, extended to the new modules; import-linter |

Failure cases to test: abbreviations, decimals, URLs, mixed Chinese and English, a segment that would exceed the maximum length, chunk boundaries, a word that cannot be cut, a language the product does not support.

## Approach

- **Joining reads "on either side" as "on both sides".** No space only when the characters before and after the boundary are both Han or CJK punctuation; a boundary between Mandarin and English gets a space. The other reading (no space when either side is Mandarin) would join `today.` and `我们` as `today.我们`, where the full stop is no longer followed by whitespace and so would not end the segment. A space next to Mandarin is harmless: whitespace between segments is dropped, and search normalises it in M4. CJK punctuation is punctuation drawn full width (Unicode East Asian width Wide or Fullwidth: `。，、「」（）！？`); Han characters are the CJK unified and compatibility ideographs.
- **The full stop** is a rule of its own beside `SEGMENT_ENDINGS`: it ends a segment only before whitespace, closing punctuation (closing brackets and quotes, and the ASCII quotes `"` `'`) or the end of the text. A full stop inside a token is always followed by the rest of the token, so `3.5`, `example.com` and the inner dots of `U.S.A.` never end one.
- **ASCII quotes** have no opening or closing form. After whitespace one opens what follows; elsewhere it closes. Without this an English `"Stop,"` starting a sentence would leave its opening quote at the end of the previous segment. This applies §19.6 step 3 ("opening quotes belong to the sentence that follows") to ASCII text.
- **Maximum segment length.** Segments are first grouped as before, then each one longer than the maximum is cut, and each part again until none is. A cut falls only between two tokens with nothing between them (Mandarin characters) or with whitespace or CJK punctuation between them: never inside a written word such as `3.5`, `1,000` or `COVID-19`, whose parts are timed by sharing one token's time. Among those places, the one after a comma (`,` or `，`) nearest the segment's middle wins; with no comma, the largest gap between tokens, nearest the middle on a tie. Whitespace and opening marks at the cut go with the second part, other punctuation with the first. Each part starts at its first token's start and ends at its last token's end, so no time is invented. A part with no place to cut (one written word) is kept whole, even if longer than the maximum: that is not real speech, and cutting it would need an invented time.
- **Language.** `LANGUAGE_CODES` maps the recogniser's names `English` and `Chinese` to `en` and `zh`. Anything else is unknown, not guessed: a Japanese video with a minute of English is not English. Only chunks whose text has speech count. Coverage is measured per chunk, in milliseconds.
- **Grouping keeps pieces, not text.** `_group_into_segments` now groups reconciled pieces into sentences, so that the cutting step can see tokens and punctuation; the text of a segment is made once, at the end. WI-005's rules are unchanged and its tests still pass.
- **Nothing here has met real audio.** Every rule above is a named constant or function with a comment saying so (OD-17 requires validation on real English and mixed videos before release, M3 slice 7).

No ADR: OD-17 is a Proposed default, confirmed; the reading of "on either side" and the handling of ASCII quotes and of uncuttable words are recorded here.

## Steps

1. Work item; OD-17 confirmed; roadmap row in progress.
2. Joining and chunk transcripts: failing tests, then the code. AC-27, C4.
3. Full stop, ASCII quotes and the maximum length: failing tests, then the code. AC-28, C1, C2, C3.
4. Purity test extended (C5); traceability; `make check`; review; evidence.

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
