# WI-038: A person opens a channel's videos from Channels, and the videos a check of past dates found, on a Videos page that filters by date

- **Status:** In review
- **Milestone:** M6
- **Requirements:** FR-06 (manual checks of past dates), FR-13 (the date range, in the user's time zone), FR-01 and FR-02 (the access rule)
- **Spec sections:** §4 (FR-06), §8 (FR-13), §11 (the Videos page, `GET /videos`); ADR-0011 (date-only publications)
- **Depends on:** WI-018 (the library), WI-019 (checks of past dates), WI-037 · no open decision

## Outcome

After a check of past dates, a person can tap "2 videos found" and see those videos. On the Channels page, a followed channel's name opens its videos. On the Videos page anyone can pick a channel and a range of publication dates and see what was published then, newest first. Today the Feed shows only the last seven days and a channel's name links nowhere, so the Videos page is hard to find.

## In scope

- **The Videos list filters by publication date.**
  - `GET /videos` takes `from` and `to`, as Search does.
  - The dates are read in the user's time zone, with the same rule as Search: one function, moved to where both can use it.
  - It still applies the access rule in the query.
  - The `from` date after the `to` date is refused with a message.
- **The Videos page can be narrowed to publication dates, compactly** (the UX review's point: on a phone, three open filters push the list down).
  - The From and To fields sit behind one "Dates" control.
  - While dates are chosen, one line says which ("Published 20 Nov 2026 to 26 Nov 2026"), with "Show all dates" beside it.
  - The choice lives in the URL, so going back returns to the same list.
  - When no video matches, the page says so and offers to show all dates again.
  - A From date after the To date is answered in place, not with an error page.
  - A date half typed on a keyboard (its year passing through 0002, 0020, 0202) is not applied until it is whole; a date in the address that the API would refuse is ignored.
- **The `channel` filter of `GET /videos` keeps taking any text**, unlike Search's (decided while building, against the engineering review's suggestion): the value is only ever a bound parameter, and an unknown channel's honest answer is the empty list that "No videos from this channel" explains; a pattern would turn a mistyped address into an error state and change an existing test for no gain.
- **A finished check of past dates links to what it found (UX-099):**
  - each channel's "N videos found" links to that channel's videos for the check's dates;
  - a check of several channels also links its summary ("3 channels checked, 4 videos found") to all of them on those dates. The engineering review's trim took this out; the UX review showed it is the usual case (a check of all the channels a person follows), so it came back.
  - There is no link when nothing was found, and none for scheduled checks or first syncs: their new videos are in the Feed.
- **A followed channel's name on the Channels page links to its videos** (`/videos?channel=…`; the owner, 2026-12-13), **and so does the channel's name on a video's page** (the UX review's point).
  - People expect a channel's name to open what NT2W holds of it.
  - The YouTube icon stays.
  - A paused channel's name is not a link: its videos are hidden while it is paused, so the list would be empty.

## Out of scope

- **The calendar date picker:** slice 14 (UX-057). It will replace the date fields on Search, Videos and Schedule together, so this item uses the same browser date fields as Search does today.
- **Choosing some channels in a check:** slice 17 (a change to FR-06).
- **The rest of the Channels page:** slice 15 (UX-008, 098).
- **The rest of the Schedule page:** slice 14 (UX-054, 057, 070).
- **Search:** unchanged, apart from its date rule being moved, not changed.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | `GET /videos` with `from` and `to` lists only the videos published on those dates in the user's time zone, newest first, alone or with `channel`; a date-only video counts by its date | integration | Videos either side of both edges in a zone ahead of UTC; one date-only video at each edge; with and without `channel`; pages with the cursor |
| C2 | The filter never widens what a user may see; a `from` after `to` is refused, and dates outside the calendar's bounds are invalid | integration | A second user's channel with videos on the dates gives nothing; a paused channel gives nothing; `from` after `to` gives 422 with the message, as Search does; a year-1900 date gives 422 |
| C3 | Search keeps its date behaviour | integration | Search's existing date tests pass unchanged after the rule moves |
| C4 | The Videos page has From and To fields behind "Dates"; choosing dates puts them in the URL, says which in one line and lists the matching videos; "Show all dates" clears them; an empty result says so; From after To is answered in place; going back restores the choice | unit + end-to-end | `video-lists.test.tsx` from the user's side; the browser test at 375 px and 1440 px with axe |
| C5 | A finished check of past dates links each channel's "N videos found" to `/videos?channel=…&from=…&to=…`, and a check of several channels its summary to `/videos?from=…&to=…`; nothing links when 0 were found, nor for scheduled checks or first syncs | unit | `schedule-page.test.tsx` with each kind of check |
| C6 | On the Channels page, an active channel's name is a link to `/videos?channel=<its YouTube ID>`; a paused channel's name is plain text; on a video's page, the channel's name is such a link | unit | `channels-page.test.tsx`: an active, a paused and a not yet synced channel; the video page's test |

Failure cases tested: wrong user and paused channel (C2); dates in the wrong order and out of range (C2); a date-only video at either edge (C1); a zone ahead of UTC (C1); a channel name that is hostile text (C5, shown as text).

## Interface

- **Key tasks:** T7 (check a specific day): after asking for past dates, see the result and get to the videos without waiting on the page. The Videos page also serves "browse historical processed videos" (§11), now reached from each channel's name.
- **States:**
  - Loading, and the list with one video or with many.
  - No video on the chosen dates, with the action that clears the dates.
  - Videos still being processed.
  - A long Chinese channel name in the check's line.
  - The phone layout with three filters.
- **Open findings addressed:** UX-099.

## Approach

- **One date rule.** Search's `_published_on_or_after` moves to the `videos` package, which owns the publication columns, and Search and the library both use it. Its meaning is unchanged: a chosen date is the user's local day, and a date-only video counts by its date.
- **The route mirrors Search's.**
  - `from` and `to` take the same bounds and the same refusal.
  - The bounds move with the rule, so that both routes share them.
- **The check's dates are known.** A manual check already has `from_date` and `to_date`, and each run names its channel, so the links need no API change.
- **A known edge.** A check counts a date-only video when its date touches the window in any time zone (ADR-0011). Near an edge it can therefore count a video dated the day before or after. The Videos filter, like Search, takes the date as given. So in that case the list can hold one video fewer than the count. That is rare (it needs a date-only video on the day just outside the range), and the alternative is worse: stretching every chosen date by a day either side, on every page. Recorded here and in a code comment where the link is built.
- **Not risky in the CLAUDE.md sense:** no change to the access rule itself, no migration. It touches a route returning user data, so it gets the security reviewer.

## Steps

1. Move the date rule and the bounds to the `videos` package; Search's tests pass unchanged (C3).
2. `from` and `to` on `GET /videos`, with the wrong-user, paused and wrong-order tests first (C1, C2); `make api-types`.
3. The date fields on the Videos page, in the URL, with the empty state (C4).
4. The links from a finished check of past dates (C5).
5. The channel's name as a link on the Channels page and on a video's page (C6).
6. `docs/ux/findings.md` (UX-099), browser test and screenshots before and after.

## Progress

2026-12-13: built, checked and reviewed; In review.

2026-12-13: approved by the owner with the trims of the engineering and UX reviews (no link for all channels at once; dates behind one control; the channel's name linked on a video's page too); building on branch `wi-038-videos-by-date`.

2026-12-13: drafted; the owner added the channel's name as a link (C6). The owner split slice 14: the date filter first (this item), the rest of the Schedule page next, and choosing some channels in a check later (slice 17).

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (change, security, UX); findings handled
- [x] What was not verified is stated

## Evidence

**Checks** (2026-12-13, after the last change): `make check`: "All checks passed!"; backend 1,714 passed; frontend 23 files, 277 tests passed. The run after the Evidence was written had 1 backend failure out of 1,714, and its name was lost (the output was filtered). The next full backend run passed 1,714 of 1,714. The new date tests and Search's passed 15 runs out of 15. The likeliest cause is the known flaky key-backup test, fixed in PR #28, which this branch does not have; this is not proven. `make browser-test`: 201 passed, 27 skipped, with axe on the dates view in light and dark at both widths. `make screenshots`: 69 passed.

**Criteria**

| Criterion | Proof |
|---|---|
| C1 | `backend/tests/integration/library/test_videos_by_date.py`: `test_wi038_c1_the_list_holds_the_videos_published_on_the_chosen_dates_in_the_users_zone` (both edges to the minute in UTC+8, a date-only video at each edge, with and without `channel`, pages of one); `test_wi038_c1_either_date_alone_limits_one_side` |
| C2 | `test_wi038_c2_the_dates_never_show_a_video_the_user_may_not_see` (another user, a paused channel); `test_wi038_c2_dates_in_the_wrong_order_or_outside_the_calendar_are_refused` |
| C3 | Search's tests, unchanged, pass after the rule moved to `videos/publication.py` |
| C4 | `video-lists.test.tsx`, "by publication date": dates into the address with the channel kept, the line that says which, "Show all dates", one date alone, no video on the dates, the wrong order answered in place without a request, dates in the address that are not dates or that the API would refuse, a half-typed year, and Back; `e2e/library.spec.ts`: "WI-038 C4" and the axe test |
| C5 | `schedule-page.test.tsx`, "the videos a check of past dates found": each channel's link, the summary's link, none for 0 found, none for a scheduled check or a first sync, a hostile channel name shown as text |
| C6 | `channels-page.test.tsx`: an active, a not yet named and a paused channel; `video-details-page.test.tsx`: the channel's name links to its videos |

**Mutation checks** (each change undone on purpose; each turned a test red):
- The backend: the dates ignored; the day read in UTC; `to` left out; a date-only video at the edge left out; the order not checked.
- Choosing dates on the page: the wrong order not caught; an address date not checked; a rolled-over day accepted; a half-typed year applied; the channel lost when the dates change; `replaceState` used instead of `pushState`.
- The links: a link for a check that found 0 videos; the dates left out of the link; the summary not linked; a paused channel's name linked.
- One break survived: linking scheduled checks too. Only a check of past dates has dates, so the `trigger` test was redundant, and it was removed.

**Screenshots** (`make screenshots`; not committed). The before shots were taken on `main` before step 1. These after shots were looked at:
- `videos-*-dates`, `-dates-open` and `-dates-empty`;
- `schedule-*-checks-details`: "2 videos found" is a link;
- `channels-*-list`: the names are links;
- the video page.

**Reviews**
- `security-reviewer`: no findings. The date conditions only narrow the access-ruled query; the user and zone come from the session; the dates are bounded; every link starts with `/videos?`.
- `change-reviewer`: ready after small fixes.
  - Fixed: the work item now says 422 and records why the `channel` pattern was left out.
  - Fixed: dates the API would refuse (30 February, 1900) are ignored on the page.
  - Fixed: Back is tested.
  - Fixed: the empty states became `NoVideos`, with early returns.
  - Left as it is: `ChosenDates` has one user, which the reviewer also rated acceptable.
- `ux-reviewer`: UX-099 fixed, with these points:
  - Fixed: a check of several channels now links its summary too.
  - Fixed: typing a date on a keyboard no longer applies 0002, 0020 and 0202 on the way to 2026. Applying them added history, sent refused requests that read "could not be loaded", and flashed the wrong-order alert.
  - Fixed: the open date fields no longer stick out past the list on a desktop.
  - Fixed: the filters sit closer together on a phone.
  - Not done: the page does not announce that the list changed after a date is chosen. No list on the site announces this (the channel filter does not either), so it is left for a change to all of them.

**Not verified**
- Typing a date on a real desktop keyboard. jsdom only simulates the values that typing produces.
- The rare edge recorded under Approach (a date-only video just outside the dates) on real YouTube data.

## Follow-ups

- No list announces that it has changed after a filter is chosen (`role="status"`); a cross-page change if it is wanted.
