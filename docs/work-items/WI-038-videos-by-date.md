# WI-038: A person opens a channel's videos from Channels, and the videos a check of past dates found, on a Videos page that filters by date

- **Status:** In progress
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
- **The `channel` filter of `GET /videos` takes the same YouTube ID pattern as Search's** (the engineering review's point).
- **A finished check of past dates links to what it found (UX-099):**
  - each channel's "N videos found" links to that channel's videos for the check's dates;
  - a check of several channels gets no extra link for all of them: each channel's line covers it (the engineering review's trim).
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
| C2 | The filter never widens what a user may see; a `from` after `to` is refused, and dates outside the calendar's bounds are invalid | integration | A second user's channel with videos on the dates gives nothing; a paused channel gives nothing; `from` after `to` gives 400 with the message; a year-1900 date gives 422 |
| C3 | Search keeps its date behaviour | integration | Search's existing date tests pass unchanged after the rule moves |
| C4 | The Videos page has From and To fields behind "Dates"; choosing dates puts them in the URL, says which in one line and lists the matching videos; "Show all dates" clears them; an empty result says so; From after To is answered in place; going back restores the choice | unit + end-to-end | `video-lists.test.tsx` from the user's side; the browser test at 375 px and 1440 px with axe |
| C5 | A finished check of past dates links each channel's "N videos found" to `/videos?channel=…&from=…&to=…`; nothing links when 0 were found, nor for scheduled checks or first syncs | unit | `schedule-page.test.tsx` with each kind of check |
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

2026-12-13: approved by the owner with the trims of the engineering and UX reviews (no link for all channels at once; dates behind one control; the channel's name linked on a video's page too); building on branch `wi-038-videos-by-date`.

2026-12-13: drafted; the owner added the channel's name as a link (C6). The owner split slice 14: the date filter first (this item), the rest of the Schedule page next, and choosing some channels in a check later (slice 17).

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check)
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (change, security, UX); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
