# WI-018: A user reads the videos of the channels they follow, and nothing else: the access rule, the Feed, Videos and Video details pages

- **Status:** In progress
- **Milestone:** M1 (slice 7) and M4 (slice 1), built as one vertical item
- **Requirements:** FR-01 (authorisation in every operation, video details and transcript retrieval named), FR-02 (shared content, isolated user data; OD-08 the visibility rule), FR-10 (Summary, Full transcript and Timestamped transcript tabs, MM:SS or HH:MM:SS, copy, a playback link per segment), FR-14 (the link, without the lead-in until M4 slice 2)
- **Spec sections:** §3, §6 (FR-10), §8 (FR-14), §10, §11 (Feed, Videos, Video details; `GET /videos`, `GET /videos/{id}`, `GET /videos/{id}/transcript`), §12 (Interface), §13 (AC-18), §17.2
- **Depends on:** WI-009 (subscriptions, the cursor helper, `two_users`), WI-013 (transcript storage), WI-015 (video metadata), WI-012 (summaries), WI-014 and WI-015 (the `process_video` job) · decisions OD-07 (ADR-0002), OD-08 (Confirmed), OD-28 (Confirmed)

## Outcome

A signed-in user opens the Feed and sees, newest first, the videos of the last seven days from the channels they actively follow, each with its channel, title, age and the start of its summary, or the stage it has reached. They can browse all their videos on the Videos page, filtered by channel, and open any of them to read its summary, its full transcript (copied in one action) and its timestamped transcript, each segment a link that opens YouTube at that moment. Nothing of a channel they do not follow, or have paused, reaches them through any of these, and asking for such a video by its ID answers exactly as a video that does not exist.

## In scope

- **The access rule**, once: `video_is_visible_to(user_id)` in `backend/src/n2watch/channels/service.py`, a SQLAlchemy condition true for a video whose channel the user follows with an enabled subscription while their account is active. Every query in this item that returns videos, transcripts or summaries has it in its `WHERE`.
- **The two-user library fixture**, `two_user_library` in `backend/tests/integration/conftest.py`: the two users of `two_users`, a channel both follow, one each follows alone, and one nobody follows, with videos in each processing state, transcripts and summaries; and `assert_answered_as_missing`, which checks that a request for something not the user's is answered exactly as one for something that does not exist.
- **A `library` feature** (backend): `GET /feed` (the last seven days, cursor-paginated), `GET /videos` (all, cursor-paginated, `channel` filter), `GET /videos/{youtube_video_id}` (metadata, processing state, summary), `GET /videos/{youtube_video_id}/transcript` (full text and timestamped segments with their playback links). Videos are named by their YouTube ID (ADR-0002); a malformed ID is "not found".
- **The processing state** a user sees, derived from the transcript's status, the video's `process_video` job and its summary: queued, transcribing, summarising, ready, failed.
- **The playback link** in one function, `playback_url` in `backend/src/n2watch/videos/playback.py`: the start floored to whole seconds; M4 slice 2 adds the lead-in there.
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

**Where the rule lives.** Who may see a video follows from subscriptions, which the `channels` feature owns, so the rule is a public function of `channels/service.py`, the module other features may import (ADR-0003). It is a condition, not a list of IDs: an `EXISTS` over the user's enabled subscription to the video's channel, joined to the user's row to require an active account, correlated with `videos` in whatever query uses it. A caller writes `.where(video_is_visible_to(user.id))` in the query that reads what it returns, so nothing is filtered after the fact, and a count or a search built on the same query counts only what the user may see. The session check already refuses suspended accounts; the account condition makes the rule complete for callers with no session, such as notification delivery (M5 slice 2).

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

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see what is not theirs
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, light and dark
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
