# WI-037: The Notifications page says what was lost and whether a fix worked, and warns before a form that cannot succeed

- **Status:** In progress
- **Milestone:** M6
- **Requirements:** FR-15 (destinations, test messages); FR-01, FR-02 (the access rule, for the lost video's title)
- **Spec sections:** §9 (FR-15), §12 Interface; `docs/ux/design-brief.md` (task T6); ADR-0018 (deliveries)
- **Depends on:** WI-022, WI-033 · no open decision

## Outcome

On the Notifications page, a person whose summary was not sent can see which video it was and open it. After fixing a destination they can see that a test went through. On a server that cannot store destinations yet, they learn that before filling in the form. Dates from another year say which year.

## In scope

The Notifications page's open findings handed on by WI-032, with the owner's choices of 2026-12-12:

- **UX-073:** the failure line names the video whose summary was lost, with a link to its page, when the person may still see that video (the access rule). It is left out when they may not, for example after unfollowing the channel.
- **UX-071:** after a test message that works, a failure line on the row turns grey and says the test just went through, so new summaries should arrive. Nothing is stored: after a reload the row shows the latest real delivery again.
- **UX-018:** while the server has no notification key, the page says so in place of the add form. The destinations already there are still listed. The list response says whether destinations can be added.
- **UX-074:** a moment from another year shows its year ("Tue 8 Dec 2025, 12:00"). This changes the shared `formatMoment`, so every page that uses it gains the year the same way.
- **UX-022:**
  - The Slack refusal names the same address as the hint (`https://hooks.slack.com/services/`).
  - The "where to find it" hints sit above their fields, as on Channels, so a phone keyboard does not cover them.
  - The last field's keyboard key says "go", because pressing it submits the form.
- **UX-102:** the token line keeps the ellipsis and the last four characters together ("…x9Qa").
- **UX-021:** the owner chose to keep the three visible buttons, because the list is usually one to three long. The finding is closed as Won't fix, with that reason.

## Out of scope

- **Channels and Admin:** slice 15, including UX-008, the row-menu question for long lists.
- **The Schedule page:** slice 14.
- **Storing test results:** not chosen (UX-071).
- **The chat message itself:** WI-033.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | A failed delivery's line names the video's title and links to its page when the user may see the video | integration + unit | `test_destination_last_delivery.py`: the list carries the video; `notifications-page.test.tsx`: the title is a link to `/videos/<id>` |
| C2 | The video is left out when the user may no longer see it, and never shows another user's delivery | integration | Unfollow the channel and the list has no video but keeps the failure; a second user's list shows none of it |
| C3 | After a test that works, a failure line turns grey and says the test went through; a failed test leaves it red; a reload shows the real delivery again | unit | `notifications-page.test.tsx`: both test outcomes, then a fresh render |
| C4 | Without a notification key, the list says destinations cannot be added and the page says so in place of the form; existing destinations are still listed | integration + unit | The list route on an app without a cipher; the page test with that response |
| C5 | A moment in another year carries the year; one in this year does not, in the user's time zone | unit | `formatting.test.ts`, including New Year's Eve in a zone ahead of UTC |
| C6 | The Slack refusal and hint name the same address; hints come before their fields; the last field's key says "go" | unit | `notifications-page.test.tsx` and the platform's unit test |
| C7 | The token's ellipsis and last characters stay on one line at 375 px | manual | Screenshot at 375 px, before and after |

Failure cases tested: wrong user (C2); a video the user may no longer see (C2); a server with no key (C4); a failed test (C3); a hostile title, which is shown as text with `lang=""` (C1).

## Interface

- **Key task:** T6 (get notified somewhere): add a destination, press Test, and see the result in place.
- **States:**
  - No destinations, one, several, and a very long name.
  - A failure with and without the video.
  - Tests that went through and that failed.
  - A server with no key.
  - Chinese titles.
- **Open findings addressed:** UX-018, 021, 022, 071, 073, 074, 102.

## Approach

- **The video (UX-073):** the latest-outcome query in `notifications/service.py` also returns the video's YouTube ID and title. The title comes only when `video_is_visible_to` holds for the user, so the access rule is decided in the query, as elsewhere. `LastDeliveryResponse` gains an optional `video`.
- **The key (UX-018):** `DestinationList` gains `can_add`, false while the app has no cipher.
- **The test result (UX-071):** stays in the row's state, which already holds it.
- **Shared code:** the year (UX-074) is a change to the shared formatter, in a commit of its own.
- **API types:** regenerated with `make api-types`.

**Why the specialist reviewer:** the query decides which titles a user may see. So this item also gets the security reviewer, and the failure-case tests are written first.

## Steps

1. The video on the failure line: the query, the response and the link, with the wrong-user and unfollowed tests first (UX-073).
2. A test that works greys the failure line (UX-071).
3. `can_add` and the notice in place of the form (UX-018).
4. The year in `formatMoment` (UX-074), on its own commit.
5. The form details and the token line (UX-022, UX-102).
6. `docs/ux/findings.md`: the seven rows Fixed, or Won't fix for UX-021; screenshots before and after.

## Progress

2026-12-12: drafted from roadmap slice 13; the owner chose the visible buttons (UX-021), a test result shown without storing it (UX-071), and naming the video with a link (UX-073).

2026-12-12: the owner approved the item; building on branch `wi-037-notifications-page-polish`.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check)
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (change and security); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
