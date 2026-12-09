# WI-020: A user finds where a word or phrase was said in the videos they follow, and opens YouTube at that moment

- **Status:** Done
- **Milestone:** M4 (slices 3, 4, 5 and 6)
- **Requirements:** FR-12 (literal matching), FR-13 (results and navigation), FR-14 (the playback link), FR-02 (only what the user may see)
- **Spec sections:** §8, §10, §11 (Search page, `GET /api/search`), §13 (AC-12 to AC-15, AC-18), §15 (no semantic search), §17.6
- **Depends on:** WI-013 (segments and the full text joined by `join_texts`), WI-007 (the joining rule), WI-015 (videos with channel and publication), WI-012 (summaries), WI-018 (the access rule and the two-user fixture, M1 slice 7) · OD-19 and OD-20 (Confirmed 2026-12-08 under the owner's delegation)

## Outcome

A signed-in user types a word or phrase on the Search page, in English or Chinese, and sees the videos they may see whose transcript, title or summary contains it literally, newest first, each with its matching sentences highlighted and a timestamp that opens YouTube three seconds before that sentence. A phrase that straddles two segments is found. Back, refresh and a copied link return the same results.

## In scope

- **Literal matching (M4 slice 3):** trim the query; refuse an empty one, one over 200 characters and one holding a NUL; NFC and lower case applied to query and text by one SQL expression; `%`, `_` and `\` escaped, so that the query is only ever a substring (AC-12, AC-13, AC-15).
- **Cross-segment matching (M4 slice 4):** occurrences are found in the joined transcript, rebuilt with WI-007's joining rule from the segments, and mapped back to the segments they touch; the link targets the first of them (AC-14).
- **Results (M4 slice 5):** `GET /api/search`: videos grouped, newest publication first with a deterministic tie-breaker, cursor pages; per video, title, channel, publication, YouTube link, the number of matches, and the matching places in time order with highlighted text as runs of plain text; title and summary matches at video level (OD-20); filters by followed channel and by publication date range. The **Search page** (brief task T2), its states, at phone and desktop widths. The access rule of WI-018 inside the query, counts included (AC-18).
- **Performance (M4 slice 6):** `pg_trgm` and trigram GIN indexes on the normalised transcript, title and summary; a statement timeout as the bound on short queries; query plans on a synthetic corpus, recorded below.
- The playback link of FR-14 with the default lead-in of 3 seconds, as a function the Feed and Video details pages can reuse.

## Out of scope

- The user's own lead-in and timezone (the Settings page, M4 slice 2). Until then the lead-in is the default 3 seconds and date filters and displayed times use the instance's default timezone.
- Semantic, stemmed, translated or Simplified/Traditional-equivalent matching (spec §15; FR-12).
- Benchmarks at production scale and SLOs (M6 slice 5).
- Highlighting by word time: a result starts at its segment, not at the word (FR-14).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-12 | `sing` and `SING` both match Singapore, Singaporean, singing, missing, using; `Singapore` matches Singaporean; `AI Singapore` matches; `Singapore` does not match 新加坡 | integration | FR-12's table, run through the search service on a real database |
| AC-13 | `新加坡` matches Chinese text containing it, with no space added between Han characters across segments | integration | Mandarin segments, single and across a boundary |
| AC-14 | A phrase split across two adjacent segments is found; its link targets the first segment it touches | unit + integration | Offsets mapped to segments; an English and a Mandarin phrase over a boundary; the link's `t=` comes from the first segment |
| AC-15 | `%`, `_`, `\`, `100%` and punctuation are literal | integration | `%` does not match text without `%`; `a_c` does not match `abc`; `\` matches a backslash |
| AC-18 | A user's search never returns, counts or hints at a video from a channel they do not follow or have paused | integration | Two users (WI-018 fixture): the second searches for the first's words; empty, with no count; a paused subscription hides its videos |
| C1 | An empty or whitespace-only query is refused without touching the library; a very long query is refused | integration | 422 for `""`, `"   "`, a query over the limit |
| C2 | Results are videos, newest publication first, ties broken by ID; pages follow with a cursor and never repeat or skip a video; matches inside a video are in time order | integration | 25 matching videos read in pages of 10; equal publication times |
| C3 | Every match is counted and the shown places are capped per video; the count says what it counts (matches) | unit + integration | A video with many occurrences |
| C4 | Text that looks like HTML or script in a transcript, title or summary comes back as plain text and is rendered as text with `<mark>` highlights | integration + component | A segment `<script>alert(1)</script> sing`; the page renders it as text |
| C5 | Title and summary matches are video-level: no timestamp is invented | integration | A video whose title only matches has no transcript places |
| C6 | A search that runs past the time limit stops and says so, without results | integration | A one-millisecond limit |
| C7 | The filters narrow by followed channel and by publication date range; a channel the user does not follow gives no results | integration | Two channels, three dates |
| C8 | Query plans can use the trigram indexes for searches of three characters or more; shorter ones are bounded by the time limit | integration + manual (recorded) | `test_query_plans.py` proves the indexes fit the query; `EXPLAIN (ANALYZE, BUFFERS)` on a synthetic library, evidence below |
| C9 | The Search page: query and filters live in the address; loading, empty, error and success states; results usable at 320 px | component + end-to-end | Vitest for states and safe highlighting; Playwright at both widths with the axe check; screenshots |

Failure cases to test: wrong user · bad or hostile input (wildcards, HTML, very long, empty) · a search that takes too long.

## Interface

- Key task T2: type the phrase, submit, one action on a result opens the video at the moment, three seconds early; going back returns to the same results at the same place.
- States: loading · empty (no query yet; no results) · error (refused query, timed out, failed) · success · long text · Chinese text · many matches in one video.
- Open findings this touches: none open for Search before this work item. Its review added UX-058 to UX-066; UX-064 stays open.

## Approach

- **One normaliser, in SQL.** Text and query are compared as `lower(normalize(x, NFC))`, computed by PostgreSQL for the indexes, for the query and for the segments a result shows. Using the database's own function in every place means the index, the filter and the highlighting can never disagree. The database's collation is libc `en_US.utf8` (the compose image's default), whose `lower` maps one character to one, so a normalised segment has the same length as its NFC text and offsets carry over to the text shown. Internal whitespace is kept literal (OD-19).
- **Escaping with backslash**, the default escape character of `LIKE`, because `pg_trgm` only understands that one when it reads a pattern.
- **Candidates in SQL, places in Python.** SQL finds the page of videos that match (transcript, title or summary), applies the access rule and the filters, orders and pages. Python then reads the segments of only those videos, rebuilds the joined text with `join_with_offsets` (the same code as `join_texts`), finds every occurrence, and maps each to the segments it touches. Counting happens only for videos already authorised.
- **Highlights as runs.** The API returns text as a list of `{text, highlighted}` runs, so that the page renders plain text nodes and `<mark>`, and no offset has to survive the move from Python's code points to JavaScript's UTF-16.
- **Stored normalised text.** The transcript and summary are long; normalising every candidate's text in every search was measured at seconds (Evidence). The database keeps `lower(normalize(x, NFC))` of each as a stored generated column (`videos.searchable_transcript`, `summaries.searchable_text`), with the trigram index on it. The writers do not change; titles are short and use an expression index.
- **Short queries** cannot use trigrams. They are bounded by a statement timeout (a setting, 5 s by default). An index on the order of results was tried and dropped: the measured plans never used it, because the matching videos are found first and then sorted.
- **The playback link** is `videos/playback.py`, FR-14's one function, `playback_url(youtube_video_id, start_ms, lead_in_seconds=3)`. WI-018 built it without the lead-in; at the merge its links on the Timestamped tab moved three seconds earlier too, as FR-14 asks of every timestamp link.
- **Where search sits.** `search` shares the `library` import layer: like the library it reads shared content as one user, through the access rule of `channels`, joining the tables of videos and summaries in one query (spec §17.6).
- **The Search page** keeps the query and the filters in the address and pushes a new history entry per search, so back returns to the previous results. A result's title opens the Video details page (WI-018); each place opens YouTube in a new tab, so the results stay where they were.

## Steps

1. Work item, roadmap, OD-19 and OD-20.
2. `join_with_offsets`; the occurrence finder and the playback link, with unit tests.
3. Migration: `pg_trgm` and the trigram indexes (an order index was tried and dropped, see Approach).
4. The search service and route without the access rule's filter, tests for AC-12 to AC-15 and C1 to C7.
5. Measure plans on a synthetic corpus (C8).
6. When WI-018 is merged: its filter inside the query; AC-18 with its fixture.
7. The Search page; browser test and screenshots; reviews.

## Progress

2026-12-08: backend built without the access rule: normalisation and escaping, cross-segment matching, the route with filters, cursor pages and the time limit, trigram indexes with stored normalised transcript and summary columns, the plan test and the measurement script. A first measurement (no access rule yet) showed that normalising each candidate's 15,000-character transcript in every search cost 5 to 6 s for frequent words; storing the normalised text as generated columns brought the same searches to 116 to 181 ms (final figures below, after the access rule). Waiting for WI-018 (the access rule) before AC-18 and the Search page. WI-018 also adds `videos/playback.py` (without the lead-in) and a `library` import layer on which search belongs: reconcile both at the merge.

2026-12-08, later: m1-integration merged twice (WI-018, then WI-019). The access rule is in all three search queries; one `playback_url` with the 3 s lead-in serves search and the library; search sits on the `library | scheduling | search` layer. Plans measured again with the access rule (Evidence). The Search page built, with component tests, browser tests on SQL-seeded data (no worker runs in the browser-test stack) and screenshots. Security, change and UX reviews done and handled (below). In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] A schema change is in the migration and builds from empty (`0001_initial`, ADR-0004)
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

### Query plans (C8), measured 2026-12-08

`backend/tests/performance/search_query_plans.py` against a throwaway PostgreSQL from the compose image (`postgres:19.0-trixie`) on this machine: 500 channels × 20 videos, 150 segments each (10,000 videos, 1,500,000 segments, 684 MB), English and Mandarin text with word frequencies roughly following Zipf's law, 100 users and 5,000 subscriptions. The measured user follows 50 channels. One run, warm cache, with the access rule in every query; first page of 20 videos. Totals are `find_videos` end to end; "main query" is the candidate query's `Execution Time` from `EXPLAIN (ANALYZE, BUFFERS)`.

| Search | Videos on the first page | Total | Main query | How the main query found candidates |
|---|---|---|---|---|
| `zebra crossing` | 4 | 53 ms | 0.682 ms | the three trigram indexes |
| `新加坡政府` | 2 | 19 ms | 0.713 ms | the three trigram indexes |
| `the` | 21 | 127 ms | 49.5 ms | transcript and title indexes; summaries scanned |
| `a` | 21 | 188 ms | 123 ms | sequential scans (too short for trigrams) |
| `zq` | 0 | 176 ms | 165 ms | sequential scans |
| `政府` | 2 | 206 ms | 185 ms | sequential scans |
| `的` | 21 | 178 ms | 132 ms | sequential scans |

Reading the segments of the page's videos took 6 to 24 ms (600 to 3,150 segments, by the segment index). Twenty-one rows are the page and the one that says another page follows.

Before the stored normalised columns, `the` took 5,116 ms (normalising every candidate's 15,000-character transcript per search); after them, 116 ms without the access rule. An index on the order of results was in the plans tried and never used, so it was dropped. Short searches scan, as expected, and stay well inside the 5 s statement timeout at this size; a library ten times larger would scan roughly ten times longer, which is what the timeout is for. `test_query_plans.py` keeps the indexes usable for searches of three characters or more.

### Screenshots

`make screenshots` writes `frontend/screenshots/search-{phone,desktop}-{light,dark}-{start,results,results-more,results-end,nothing-found,timed-out}.png` (not committed). Looked at after the last change to the page: the results with a 143-match video, a Chinese title match, an hour-long transcript, a video not yet transcribed and a summary-only match; nothing found with filters on; the timeout. The first look found UX-066, fixed before the review.

### Reviews and what was done

- **Security** (no finding above low). Low: extreme dates (`0001-01-01`, `9999-12-31`), a NUL in `q` or `channel`, gave a 500; now refused with 422 at the route, with tests. Low: many parallel short searches by one user can hold the API's connection pool for up to the timeout each; left for the open rate-limit decision (spec §16), see Follow-ups.
- **Change.** Search assumed a libc UTF-8 locale without checking it: the migration now refuses a database whose `lower()` is ASCII-only or changes lengths, with a test on a C-locale database. The setting said "one search" where the timeout applies per statement: reworded in the setting and `.env.example`. `_Place.shown` and the `shown` local renamed; the module docstring's file name corrected; `_join_like` replaced by `join_with_offsets` on the compared texts. A route test for the 503 `search_timed_out`. An end-to-end test named AC-13 without testing it renamed. AC-16 to AC-18 traced. A stale `t=154s` in a library test stub corrected. The difference between the filter's timezone (the instance's) and the dates shown (the browser's) is recorded below, for M4 slice 2.
- **UX** (UX-058 to UX-065): all fixed but UX-064 (the expanded places and the scroll position are not kept across back), which stays open at severity 2.

### Checks

Run on 2026-12-08 at commit 037cfa6, after the last code change (m1-integration at e3641cd merged):

- `make check`: exit 0. `211 files already formatted`; `All checks passed!`; `Contracts: 1 kept, 0 broken.`; `Success: no issues found in 211 source files`; `1200 passed in 108.36s`; frontend `Tests  180 passed (180)`; API types up to date.
- `make browser-test`: exit 0, `146 passed (17.7s)`, `5 skipped` (phone-only or desktop-only tests in the other project).
- `make screenshots`: exit 0, `53 passed (13.5s)`.

### Not verified

- With a screen reader (whether the result count is announced), at 200% zoom, or on a real phone's keyboard; the 320 px check and axe ran in Playwright only.
- Plans at production scale; the measurement is one run on this machine.
- A database other than the compose image's; the migration now refuses one whose `lower()` would break search, tested with the C locale only.

## Follow-ups

- **M4 slice 2 (Settings):** the user's own lead-in and timezone. Until then the date filter uses the instance's timezone while the page formats dates in the browser's, so near midnight a date shown and a date filtered can differ by one day.
- **Rate limits (spec §16, open):** a cap on concurrent searches per user, or a small pool of their own, so that one user's short searches cannot hold the API's connections (security review, low).
- **Search budget:** the statement timeout applies per statement; a search runs up to three. A whole-search budget would need the remainder set before each statement.
- **Short searches** scan; measured at 123 to 185 ms on 10,000 videos. A frequent word also scans the summaries (49.5 ms for `the`). Re-measure at production scale in M6 slice 5; the timeout is the bound meanwhile.
- **UX-064:** keep a result's expanded places and the scroll position across back.
- **Announcing the count:** the status line is inserted already filled, which some screen readers do not announce; check by hand with VoiceOver.
