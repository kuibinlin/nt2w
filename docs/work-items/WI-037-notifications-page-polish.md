# WI-037: The Notifications page says what was lost and whether a fix worked, and warns before a form that cannot succeed

- **Status:** In review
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
  - The "where to find it" hints sit above their fields, as on Channels, so a phone keyboard does not cover them. This is a change to the shared `FormField`, so every form with a hint gains the same order: registration, change password, settings and the administrator's create-account form.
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
- **Shared code:** the year (UX-074) is a change to the shared formatter, and the hint before its field (UX-022) a change to the shared `FormField`, each in a commit of its own.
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

2026-12-13: built, checked and reviewed; In review.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (change and security); findings handled
- [x] What was not verified is stated

## Evidence

**Checks** (2026-12-13, after the last change): `make check`: "All checks passed!"; backend 1,710 passed; frontend 23 files, 265 tests passed. `make browser-test` (after step 5): 199 passed, 27 skipped. `make screenshots`: 69 passed.

**Criteria**

| Criterion | Proof |
|---|---|
| C1 | `backend/tests/integration/notifications/test_destination_last_delivery.py::test_wi037_c1_a_failed_delivery_names_its_video_while_the_user_may_see_it` (list and PATCH); `notifications-page.test.tsx`: the title is a link to `/videos/<id>`, and a hostile or missing title is shown as text with `lang=""` |
| C2 | `test_wi037_c2_the_video_is_left_out_once_the_user_may_no_longer_see_it[pause, unfollow]`; another user: `test_c8_another_users_deliveries_never_appear_in_the_list` (compares the whole response) |
| C3 | `notifications-page.test.tsx`, "a test message after a failed summary": a working test greys the line and puts its news first, and a reload shows the real delivery; a turned-off destination is told to turn it on; a summary that fails after the test turns it red again; a failed test leaves it red |
| C4 | `test_notification_destinations.py::test_wi037_c4_the_list_says_whether_destinations_can_be_added_and_still_lists_them`; three page tests (the notice in place of the form, the destinations still listed, the empty state's wording) |
| C5 | `frontend/src/shared/lib/formatting.test.ts`: this year, another year either way, and New Year's Eve in Singapore against London; the page tests fake the date, so they do not change on 1 January |
| C6 | `test_destination_fields.py::test_wi037_c6_a_url_on_another_host_is_refused_naming_the_start_the_form_shows`; page test: each hint comes before its field, `enterkeyhint` is "next", then "go" on the last field |
| C7 | Unit test: the ending is one `whitespace-nowrap` span. Manual, 2026-12-13: in `notifications-phone-light-last-delivery.png` at 375 px, "…x9Qa" and "…789=" move to the next line whole; before, "x9Qa" was alone on the next line |

**Mutation checks** (each change undone on purpose; each turned a test red): the access rule taken out of the video join; `can_add` always true; the Slack path left out of the refusal; the year never shown; this year decided in UTC, for now and for the moment (the second survived at first: the New Year test was rewritten so that UTC and Singapore disagree, commit 1ce6324); the test result ignored; the test's time not compared with the failure; the news put back after the failure; the turned-off state ignored; the nowrap span removed; the last key "next"; the form always shown; the hint put back after the field.

**Screenshots**, phone and desktop, light and dark (`make screenshots`; not committed). The before shots were taken on `main` before step 1. The after shots were looked at:
- `last-delivery`: the video is named, as a link.
- `tested-after-failure`: the note is grey, with its news first.
- `not-set-up`: the notice is shown in place of the form.
- `refused`: the hint is above the field and matches the refusal.
- `register`, `settings`, `change-password`: each hint comes before its field.

**Reviews**
- `security-reviewer`: no findings. The access rule is decided in the join's ON clause, with the owner's id, for both the list and the PATCH. `can_add` discloses no more than refusing an add already does.
- `change-reviewer`: ready after small fixes.
  - Fixed: the change to the shared `FormField` is now in scope and approach.
  - Fixed: Evidence and the dated C7 check are written.
  - Fixed: a note could stay grey when a refetch brought a failure newer than the test. Now the note shows only for a test newer than the failure, with a test.
  - Left as it is: `_last_delivery(row: Any)`. Its docstring names the columns, and typing a SQLAlchemy row adds more than it explains.
- `ux-reviewer`: UX-018, 022, 071, 073, 074 and 102 look fixed; UX-021 is Won't fix by the owner's choice.
  - Fixed: after a working test, the line ended with "Check this destination…". It now puts the news first, and the failure follows as "Before that, …".
  - Recorded as UX-103 (Open): on a server with no key, the rows still say "On" and offer a test.
  - Left as it is: the notice does not tell an administrator how to set the key. Setting it is the operator's job, and `docs/operations/setup.md` describes it.
  - Left as it is: on a server with no key, the form shows until the list has loaded. Starting with the notice would make the form jump in on every other server, which is the usual case.

**Not verified**
- The phone keyboard's "go" key on a real phone. The attribute is tested.
- A moment from another year on a page in a browser. `formatMoment` is unit tested.

## Follow-ups

- UX-103: the rows on a server with no key (above).
