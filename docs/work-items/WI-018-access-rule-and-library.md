# WI-018: A user reads the videos of the channels they follow, and nothing else: the access rule, the Feed, Videos and Video details pages

- **Status:** Done
- **Milestone:** M1 (slice 7) and M4 (slice 1), built as one vertical item
- **Requirements:** FR-01 (authorisation in every operation, video details and transcript retrieval named), FR-02 (shared content, isolated user data; OD-08 the visibility rule), FR-10 (Summary, Full transcript and Timestamped transcript tabs, MM:SS or HH:MM:SS, copy, a playback link per segment), FR-14 (the link, without the lead-in until M4 slice 2)
- **Spec sections:** §3, §6 (FR-10), §8 (FR-14), §10, §11 (Feed, Videos, Video details; `GET /videos`, `GET /videos/{id}`, `GET /videos/{id}/transcript`), §12 (Interface), §13 (AC-18), §17.2
- **Depends on:** WI-009 (subscriptions, the cursor helper, `two_users`), WI-013 (transcript storage), WI-015 (video metadata), WI-012 (summaries), WI-014 and WI-015 (the `process_video` job) · decisions OD-07 (ADR-0002), OD-08 (Confirmed), OD-28 (Confirmed)

## Outcome

A signed-in user opens the Feed and sees, newest first, the videos of the last seven days from the channels they actively follow, each with its channel, title, age and the start of its summary, or the stage it has reached. They can browse all their videos on the Videos page, filtered by channel, and open any of them to read its summary, its full transcript (copied in one action) and its timestamped transcript, each segment a link that opens YouTube at that moment. Nothing of a channel they do not follow, or have paused, reaches them through any of these, and asking for such a video by its ID answers exactly as a video that does not exist.

## In scope

- **The access rule**, once: `video_is_visible_to(user_id, video_channel_id)` in `backend/src/nt2w/channels/service.py`, a SQLAlchemy condition true for a video whose channel the user follows with an enabled subscription while their account is active. Every query in this item that returns videos, transcripts or summaries has it in its `WHERE`.
- **The two-user library fixture**, `two_user_library` in `backend/tests/integration/conftest.py`: the two users of `two_users`, a channel both follow, one each follows alone, and one nobody follows, with videos in each processing state, transcripts and summaries; and `assert_answered_as_missing`, which checks that a request for something not the user's is answered exactly as one for something that does not exist.
- **A `library` feature** (backend): `GET /feed` (the last seven days, cursor-paginated), `GET /videos` (all, cursor-paginated, `channel` filter), `GET /videos/{youtube_video_id}` (metadata, processing state, summary), `GET /videos/{youtube_video_id}/transcript` (full text and timestamped segments with their playback links). Videos are named by their YouTube ID (ADR-0002); a malformed ID is "not found".
- **The processing state** a user sees, derived from the transcript's status, the video's `process_video` job and its summary: queued, transcribing, summarising, ready, failed.
- **The playback link** in one function, `playback_url` in `backend/src/nt2w/videos/playback.py`: the start floored to whole seconds; M4 slice 2 adds the lead-in there.
- **Pages:** Feed (`/`), Videos (`/videos`), Video details (`/videos/[videoId]`) with Summary, Full transcript and Timestamped transcript tabs, the tab in the address; every state; `content-visibility: auto` for long transcripts; `lang` on summary and transcript from their language; phone and desktop.
- Signed-out and wrong-user tests for each page and route.

## Out of scope

- The lead-in, its clamp and the Settings page: M4 slice 2 (FR-14, AC-16, AC-17). Here the link starts at the segment's own second.
- Search (M4 slices 3 to 6); the search slice uses `video_is_visible_to` and `two_user_library`.
- Marking new items as seen (design brief, person 1): needs per-user read state; a follow-up.
- Why a video failed, in words for the user: the job records an internal error only; the page says that processing failed. Showing a stored, user-facing reason is a follow-up for the pipeline (M3 slice 7).
- A summary that failed: the summary stage has no job yet (M3 slice 7), so a transcribed video without a summary shows "summarising".
- Per-segment language: segments store none; a transcript's `lang` is the video's language.
- Times in the user's time zone: users have no time zone until M4 slice 2; dates are shown in the browser's.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-18 (direct request) | A user who requests another user's video, or one whose channel they do not follow, gets exactly the answer for a video that does not exist, on details and transcript, and no list, page or count includes it | integration (written first) | `two_user_library`; `assert_answered_as_missing` on both routes; lists read page by page |
| C1 | The rule: a video is visible exactly while the user has an enabled subscription to its channel and an active account. Pausing or removing a subscription hides every video of that channel, including ones already seen; resuming shows them again; another user's subscription to the same channel changes nothing for this one; a video of a shared channel published before the user followed it is visible (shared content is reused, FR-02) | integration (written first) | Service-level and route-level, each case |
| C2 | The rule is in the query: lists are complete and correct across page boundaries when visible and invisible videos interleave; a suspended account's session is refused, and the rule alone (asked directly) gives a suspended user nothing | integration (written first) | Small pages with interleaved rows; the condition evaluated for a suspended user |
| C3 | Feed: newest publication first, only the last seven days, cursor pages without gaps or repeats, date-only videos placed by their date; Videos: the same order without the window, filtered by channel; a channel the user does not follow gives an empty list; a malformed cursor answers 400; a page size out of bounds answers 422 | integration | `two_user_library` plus added videos |
| C4 | Details: metadata, the processing state (queued, transcribing, summarising, ready, failed) and the newest summary; transcript: the full text and the segments in order with integer milliseconds and a playback link floored to the second; a video without a complete transcript has no full text and no segments; untrusted text (a title or segment holding markup) is returned as it was stored, as JSON strings | integration + unit | `two_user_library`; `test_playback.py` |
| C5 | Signed out, every route answers 401, and each page sends the person to sign in | integration + end-to-end | No cookie; each page in a fresh browser |
| C6 | Feed, Videos and Video details show loading, empty, still processing, failed, error and success; long and Chinese text; the tab is in the address and survives a reload; copy puts the full transcript on the clipboard; every timestamp is a link to YouTube at that second, opening in a new tab; a missing or not-yours video shows the same "not found" | component | Vitest with a stubbed API |
| C7 | In a real browser at phone and desktop widths, against the real API with seeded content: the feed shows a followed channel's video and not an unfollowed one's; the video opens, its tabs switch, a timestamp links to YouTube; another channel's video by its ID shows "not found"; axe passes in light and dark; nothing scrolls sideways at 320 px | end-to-end | `make browser-test` |

Failure cases to test: wrong user (AC-18, C1, C2) · paused, removed, suspended (C1, C2) · bad or hostile input (malformed IDs and cursors, markup in titles and transcripts: C3, C4).

## Interface

- Key tasks: **T1** (from the feed, without a click: channel, title, age, the start of the summary; on a phone, the first item on the first screen), **T4** (the state on the feed item and the video page), **T5** (switch tabs without losing place; copy in one action).
- States: loading · empty (no channels; nothing in seven days; nothing for this channel) · still processing (queued, transcribing, summarising) · failed · error · success · not found · long titles and summaries · Chinese text · very long transcripts.
- Open findings for these pages: none (UX-006 concerns the shell).

## Approach

**Where the rule lives.** Who may see a video follows from subscriptions, which the `channels` feature owns, so the rule is a public function of `channels/service.py`, the module other features may import (ADR-0003). It is a condition, not a list of IDs: the video's channel is among the channels the user follows with an enabled subscription, from a subquery joined to the user's row to require an active account. The caller names the channel column of the video row its query reads, `.where(video_is_visible_to(user.id, Video.channel_id))`, so that the rule never relies on SQLAlchemy correlating it to some `videos` in the outer query: an `EXISTS` that did so let everything through when the query started from transcript segments or used an aliased `videos` (found in review; a test now covers it). The caller puts it in the query that reads what it returns, so nothing is filtered after the fact, and a count or a search built on the same query counts only what the user may see. The session check already refuses suspended accounts; the account condition makes the rule complete for callers with no session, such as notification delivery (M5 slice 2).

**Paused hides.** FR-02 and OD-08 say "active subscriptions only", and the Channels page already tells people that pausing hides a channel's videos from feed and search. Pausing and removing therefore hide every video of the channel, seen or not; resuming shows them again. Nothing is deleted.

**A `library` feature above the features it reads.** Feed, Videos and Video details read videos, channels, summaries and jobs together. The feature sits on an import layer of its own above the features line, as `discovery` sits above `videos`, so its queries can join those tables; search will join it on that line. It has no tables.

**Order and window.** Lists are newest publication first. A date-only video (ADR-0011) has no time, so it is placed at the start of its date in UTC for ordering only; nothing shows that time. The cursor holds that sort time and the video's ID (the existing helper). The Feed is the last seven days, so it ends ("You are caught up") and points to Videos for the rest.

**Processing state** is derived in the query from what is stored: a complete transcript and a summary is ready; a complete transcript alone is summarising; otherwise the newest `process_video` job says queued (queued, waiting to retry, or none yet), transcribing (running) or failed. The job's error text is internal and is not shown.

**Transcripts** are read in one statement with the rule, as `read_transcript` is (WI-013), so a replacement committing meanwhile cannot mix two transcripts. The pipeline's readers in `videos/transcripts.py` stay userless.

**Pages.** The Feed and Videos lists are TanStack infinite queries with "Show more", as Channels. Video details is one client component with the tab in `?tab=`, the summary first; the transcript is fetched only when it is complete. Segments render as a list of links with `content-visibility: auto`; nothing is injected as HTML.

## Steps

1. Work item; roadmap rows in progress.
2. Failure tests first: the rule and the routes, with the two-user library fixture (AC-18, C1, C2, C5).
3. The rule, the `library` service and routes, the playback link (C3, C4); API types.
4. Pages and component tests (C6); browser tests with seeded content and screenshots (C7).
5. Done-check: change, security and UX reviews.

## Progress

2026-12-08: built as planned. Failure tests first (`test_library_access.py` failed at import before the rule existed), then the rule, the `library` service and routes, the pages and their tests, and browser tests against seeded content. Done-check: three reviews (below); their findings changed the rule's signature (it names the video's channel column) and twelve things on the pages (UX-023 to UX-034).

### Decisions taken (under the owner's delegation; owner to confirm)

- **The feed is the last seven days** (`FEED_PERIOD`), by publication, so that it ends ("You are caught up", design brief person 1) and the Videos page holds the rest. The specification says only "recent summaries" (§11).
- **Paused hides everything of the channel**, already-read videos included, and resuming shows it again (FR-02 "active subscriptions only", OD-08; the Channels page already says so). Nothing is deleted.
- **The rule also requires an active account**, though sessions of other accounts are refused already: notification delivery (M5 slice 2) will use the rule with no session.
- **Videos whose processing has not finished are visible**, with their state where the content would be (design brief T4); OD-08's "processed videos" is read as the videos the system processes, not only finished ones.
- **The readable transcript is returned in paragraphs of five segments**, joined with WI-007's rule, so the words are exactly the stored full text's (tested); the stored `full_transcript` is unchanged. FR-10 asks for paragraphs; time gaps could make better breaks later.
- **The newest summary is shown** when a video has several (another model or configuration).
- **A failed video's reason is not shown**: the job's `last_error` is internal (it can hold paths). The page says that processing failed and that an administrator can see why.
- **`library` is an import layer of its own above the features line** (`backend/pyproject.toml`), like `discovery` above `videos`: it reads channels, summaries, jobs and videos together. Search can join it on that line.
- **The playback link is built on the server** (`videos/playback.py`), as the specification's search response does, so that M4 slice 2 adds the user's lead-in in one place.
- The Feed's navigation item is current on `/videos` and every video page. The Videos page is titled "All videos", as the links to it say.
- **Shared history is visible to a new follower** (C1): following a channel shows the videos already processed for it, whenever they were published. In a small deployment this tells a new follower that someone else follows, or followed, that channel. FR-02 allows reusing shared content; whether this inference is acceptable is for the owner to confirm (security review, low).
- **A summary is shown as headings, paragraphs and lists**, read line by line from the model's plain text (`summary-text.ts`), never as HTML. The Feed shows its first part (the overview) without the heading.
- **Content `lang` is `zh`, not `zh-Hans`**: the script is not stored (the ASR language code is `zh`), and the styles key on `:lang(zh)`. The rule's examples name `zh-Hans`; a stored script would allow it later.
- **The third tab reads "Timestamped" on a phone** and "Timestamped transcript" (FR-10) on wider screens and to screen readers, so that three tabs fit 320 px.
- **The tab panels stay mounted**, hidden while not chosen, so that each tab keeps its scroll place (T5). A transcript is fetched once a video has one, whichever tab is open, as before.
- The Feed page's former reading sample is gone; the shell's reading-text browser test (WI-004 C4) now measures a real summary and transcript from the seed, and its skip-link test expects the Feed's first link, "All videos".

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see what is not theirs
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, light and dark
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All run in this session after the last code change, on branch `wi-018-access-rule-library` (up to date with `m1-integration` at 6f91180).

- `make check`: exit 0. "176 files already formatted", "All checks passed!", "Contracts: 1 kept, 0 broken.", "Success: no issues found in 176 source files", "1038 passed in 79.51s (0:01:19)", Vitest "Test Files 16 passed (16)", "Tests 150 passed (150)", "All matched files use Prettier code style!", API types regenerated and unchanged.
- `make browser-test`: exit 0, "112 passed (15.3s)", "3 skipped" (the width-specific tests of `shell.spec.ts`, each skipped in the other project).
- `make screenshots`: exit 0, "45 passed (10.6s)". Looked at: Feed list and empty (phone light), Video details summary (phone light, desktop dark), timestamps (phone dark), failed (desktop light), not found (phone light), Chinese (phone light).
- Mutation checks (the rule changed by hand, tests run, change undone): rule removed from the lists, 7 failed; from the transcript, 2 failed; `enabled` dropped, 2 failed; the account condition dropped, 1 failed; the rule as an auto-correlated `EXISTS` (the first version), `test_c1_the_rule_holds_in_a_query_that_starts_from_transcript_segments` failed.
- AC-18: `backend/tests/integration/test_library_access.py::test_ac18_*` and `frontend/e2e/library.spec.ts` "C7, AC-18"; recorded in `docs/traceability.md`.
- Reviews:
  - security-reviewer: no exploitable finding. Medium (latent): the rule failed open if a caller's query did not have the plain `videos` table in its FROM (segments, an alias). Fixed: the rule takes the video's channel column and uses a self-contained subquery; a test reads segments through an aliased `videos`. Low: shared history tells a new follower that someone else follows the channel; recorded as a decision for the owner. Missing tests added: pending and rejected accounts, 401 on every route for an inactive account, a made-up cursor at a hidden video's place, the filter by a paused channel.
  - change-reviewer: ready after small fixes. Fixed: the Feed's date-only videos tested; the test recipe renamed `SeededVideo` (it shared a name with the service's `LibraryVideo`); the filter reads every page of subscriptions; a "no channels" empty state; the search-params stub moved to `frontend/src/shared/testing/`; the `zh` and tab-label choices recorded above. The rule's failure mode as for security.
  - ux-reviewer: twelve findings, recorded as UX-023 to UX-034 in `docs/ux/findings.md`; eleven fixed (UX-023, severity 3, among them), UX-033 (no preview on All videos) left open for the owner.

Not verified: the rule's query plans on a large database (no index on the sort expression yet); real model summaries against the summary reader (tested on the prompt's format and its likely variants); a real screen reader (axe and accessible names only); the worker's `find_input` path, so that `process_video` cannot succeed without a complete transcript, is not wired yet.

## Follow-ups

- Search (M4 slices 3 to 6) and notification delivery (M5 slice 2) use `video_is_visible_to(user_id, <the video row's channel column>)` and the `two_user_library` fixture. A notifications module importing `channels.service` may need its import layer reviewed.
- The lead-in and the user's time zone: M4 slice 2, in `videos/playback.py` and the date labels.
- Marking feed items as seen (design brief, person 1): per-user read state.
- A user-facing reason for a failed video, and a failed-summary state: M3 slice 7.
- Per-segment language, and the script (`zh-Hans`/`zh-Hant`) for `lang`.
- An expression index for the lists' sort time when feeds grow (M4 slice 6 or M6 slice 5).
- Owner to confirm: the decisions above, especially shared history for new followers, and UX-033.
