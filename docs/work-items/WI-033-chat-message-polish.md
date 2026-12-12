# WI-033: The chat message says what the video is at a glance, how long it is, whether it is new, and that there is more

- **Status:** In review
- **Milestone:** M6
- **Requirements:** FR-16 (what a notification includes); AC-32
- **Spec sections:** §9 (FR-16), §12 Interface; `docs/ux/design-brief.md` (task T9); ADR-0018 (one message per video; kinds of delivery)
- **Depends on:** WI-022 · no open decision

## Outcome

A person deciding from the chat message alone, on a phone, can tell the title from the channel, see how long the video is, see at once when an older video is not a new upload, and knows the full summary is in NT2W even when the message has no link to it.

## In scope

The chat message's open findings, with the owner's choices of 2026-12-12:

- **UX-077:** the first line is the title, then the channel after a middle dot: `The Future of AI in Singapore · AI Technology`.
- **UX-076:** a video from a first sync or a check of past dates (delivery kinds `initial` and `historical`) starts with `Earlier video, published 5 Dec 2026`; a new upload's message is unchanged.
- **UX-100:** the footer gives the video's length, in the Feed's words ("16 min", "1 hr 2 min", "Under 1 min"), when it is known.
- **UX-075:** without the instance's public address, the footer says `More in NT2W: the full summary and the transcript.`, without a link.
- **UX-078:** an overview the model broke over several lines is joined as the transcript is (`transcription.joining.join_texts`): no space between two Han characters or CJK punctuation.

## Out of scope

The rest of what WI-032 handed on, now its own slices on the roadmap (M6, slices 13 to 15): the Notifications page (UX-018, 021, 022, 071, 073, 074, 102), the Schedule page (UX-054, 057, 070, 099), and Channels with Admin (UX-008, 098, 101). UX-006 and UX-033 are asked when their pages are next changed. Saying on Channels that a first sync sends messages: not chosen.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The first line is the title, a middle dot, then the channel; a title with a colon of its own reads unambiguously | unit | `test_message.py`: a title holding a colon |
| C2 | An `initial` or `historical` delivery's message starts with "Earlier video, published <date>", in the user's time zone; a `new` one does not | unit + integration | `test_message.py` for each kind; a delivery test that the kind reaches the message |
| C3 | A known length is in the footer, in the Feed's words; an unknown one is left out | unit | `test_message.py`: 15:40 → "16 min", 3,720 s → "1 hr 2 min", 20 s → "Under 1 min", none |
| C4 | Without a public address the footer says there is more in NT2W, with no link; with one, it links as before (AC-32) | unit | The two AC-32 tests, extended |
| C5 | A Chinese overview over several lines has no stray space after a full stop; an English one is still joined with spaces | unit | `test_message.py`: both languages |
| C6 | The message still fits each platform's limit, the first line and the footer always stay, and nothing from outside becomes markup, a mention or a link | unit | The existing limit and escaping tests, run with the new lines |

## Interface

- Key task: T9 (act on a notification, on a phone): the message alone is enough to decide.
- Open findings addressed: UX-075, UX-076, UX-077, UX-078, UX-100.

## Approach

`VideoNotice` gains the delivery's kind and the video's length; `deliveries.py` already reads both rows. `message.py` stays pure. The length's wording follows `formatDuration` in the frontend, so the Feed and the message agree.

## Steps

1. The first line and the joined overview (UX-077, UX-078), with their tests.
2. The length and the "more in NT2W" line in the footer (UX-100, UX-075).
3. The age line for older videos, through `VideoNotice` and `deliveries.py` (UX-076).
4. `docs/ux/findings.md`: the five rows Fixed.

## Progress

2026-12-12: drafted from WI-032's hand-over; cut to the chat message, and the owner chose the first line, the age line and the split.

2026-12-12: the owner approved the item; building on branch `wi-033-chat-message-polish`.

2026-12-12: built in the four steps, reviewed, and handed over for review.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for AC-32
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

Run on 2026-12-12, after the last code change (the review fixes; the commit after it changes only this file):

- `make check`: exit 0. "All checks passed!", "Contracts: 1 kept, 0 broken.", "Success: no issues found in 299 source files", "1704 passed in 222.24s"; Vitest "Test Files 23 passed (23)", "Tests 252 passed (252)"; API types up to date.

Tests by criterion (unit tests in `backend/tests/unit/notifications/test_message.py`, integration tests in `backend/tests/integration/notifications/test_deliveries.py`):

- C1: `test_wi033_c1_a_title_with_a_colon_of_its_own_reads_unambiguously`; `test_t9_the_first_line_says_what_the_video_is_and_the_second_why_it_matters`; `test_t9_a_missing_title_or_channel_name_is_said_plainly`.
- C2: `test_wi033_c2_*` in both files: both earlier kinds, the user's day (20:00 UTC on 6 December is 7 December in Singapore), a date only, a new upload; the integration test checks each delivery's kind and the first line sent.
- C3: `test_wi033_c3_*`: 940 s, 3,720 s, 7,200 s, 20 s and 150 s (half a minute rounds up, as in the Feed), and an unknown length; the integration `test_ac32_*` sees the stored 600 s as "10 min".
- C4: `test_ac32_*` in both files (AC-32 in `docs/traceability.md`).
- C5: `test_wi033_c5_*`, Chinese and English.
- C6: `test_c6_*` and `test_c7_*`, run with the new lines; `test_wi033_c6_an_earlier_videos_first_lines_stay_when_the_overview_is_cut`.

Each change was undone on purpose and a test failed: the overview joined with spaces; Python's `round`, which rounds 2.5 to 2; the date taken in UTC; the old "Channel: Title" line; the kind or the length not passed by `deliveries.py`.

Assertions changed on purpose: the AC-32 tests without an address expected no "NT2W:" in the text, and now expect the "More in NT2W" line, with exactly one link (YouTube's); one C6 test's expected ending now includes that line.

Review (`change-reviewer`): ready, no defects; checked that joining with `join_texts` cannot undo the mention and link protections. Fixed: the cut-overview test now checks the footer stays; the module docstring's opening no longer calls the title the first line. Not changed: the integration C2 test checks the age line's prefix, not the time zone, which the unit test proves and which reaches the message by the same argument as before. Noted, older than this item: a domain in non-Latin script (`例子.中国`) is not broken up.

Not verified: a real message on a phone or in Telegram, Google Chat or Slack (sending one is the owner's to allow); whether those platforms make a link of a domain in non-Latin script.

## Follow-ups

- Domains in non-Latin script in titles and summaries are not broken up, so a platform may make a link of them (found in review; older than this item).
