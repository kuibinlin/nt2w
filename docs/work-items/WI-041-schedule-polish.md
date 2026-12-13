# WI-041: Schedule says when there is nothing to check, writes chosen dates as the page does, shows the range limit first, and asks before unsaved changes are lost

- **Status:** In review
- **Milestone:** M6 (release readiness: interface polish)
- **Requirements:** FR-05, FR-06 (schedules and checks of past dates)
- **Spec sections:** §4, §11
- **Depends on:** WI-019 (Schedule)

## Outcome

Someone with no channels switched on sees, in place of the check form, that there is nothing to check and a link to Channels. When checking dates, each chosen date is written out beside its field in the page's own form ("5 Dec 2026"), and a range says before it is sent that it may cover up to the operator's limit (31 days by default). A check's status badge stays beside its title on a phone. Following "Change it in Settings" or closing the tab with unsaved changes to the automatic checks asks first.

Approved by the owner's plan of 2026-12-13 (the smaller Schedule slice, fifth of five pieces): UX-054; the cheaper UX-057 (native date fields, the date written out, the limit up front, the badge layout; no custom calendar); UX-070 guarding only the Settings link and closing the tab.

## In scope

- **UX-054.** When the channel list has loaded and holds no channel that is switched on, the "Check a date" section shows a note linking to Channels in place of its form.
- **UX-057.** `GET /schedule` gains `max_check_days` (`NT2W_SYNC_MAX_DAYS`). Below "Several dates" the form says "Up to N days." Each date field writes its chosen date beside it, in the page's form. The badge stays on the title's line.
- **UX-070.** While the automatic checks have unsaved changes, following "Change it in Settings" asks with a confirmation, and closing or reloading the tab asks through the browser's own `beforeunload` prompt.

## Out of scope

- A custom calendar and hour and minute pickers: dropped by the owner on 2026-12-13.
- Guarding every way off the page (the navigation, Back): the owner chose the Settings link and closing the tab.
- Choosing some channels in a check (roadmap row 17): dropped for now by the owner on 2026-12-13.
- The automatic checks form with no channels: saving times for later stays possible.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | With no channel switched on, "Check a date" shows a note with a link to Channels and no form; with one, the form | component | Vitest with the fake API |
| C2 | `GET /schedule` gives `max_check_days` from the setting | integration | Reads the schedule |
| C3 | With "Several dates" chosen, the form says "Up to N days." before anything is sent | component | Vitest |
| C4 | A chosen date is written out beside its field in the page's form | component | Vitest |
| C5 | A check's badge stays on its title's line on a phone, however long the title | end-to-end | The phone project serves a long range; the badge's top lies within the title's first line |
| C6 | With unsaved changes, following "Change it in Settings" asks; "Stay" keeps the changes, "Leave" goes; without changes it goes at once; closing the tab is guarded only while changes are unsaved | component | Vitest: the link, and the `beforeunload` listener |

## Interface

- Key tasks: T7 (check a past date), T5 (set the automatic checks).
- States: no channels · one or more · a date chosen · none · range · unsaved changes.
- Findings addressed: UX-054, UX-057, UX-070.

## Approach

The note uses the channel list the form already loads; while it loads, the form shows as before, so nothing jumps for the common case. The limit is a setting, so the page reads it from the schedule it already loads, not a copy. The Settings link is guarded by an in-page question, not `window.confirm`, so that its buttons say what happens; `beforeunload` is the only guard a browser allows for closing a tab.

## Steps

1. Work item, roadmap row 14.
2. `max_check_days` (C2), `make api-types`.
3. The check form (C1, C3, C4); the badge (C5); the guard (C6).
4. Screenshots, browser test, findings, `/done-check`.

## Progress

2026-12-13: started from the owner's plan. Built, reviewed and handed over the same day; see Evidence.

## Done checklist

- [x] Every criterion has a passing test
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after
- [x] Nothing unlisted was added
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (change, UX); findings handled
- [x] What was not verified is stated

## Evidence

Checks, run on 2026-12-13 after the last code change:

- `make check`: exit 0; backend 1,716 passed, frontend 284 passed.
- `make browser-test`: 203 passed, 27 skipped (the @screenshot tests).
- `make screenshots`: 69 passed.

Criteria:

| Criterion | Test |
|---|---|
| C1 | `frontend/src/features/schedule/schedule-page.test.tsx`: "C1 (UX-054): with no channel switched on, says there is nothing to check and links to Channels instead of the form" (a paused channel only), and "C1: with a channel switched on, offers the form" |
| C2 | `backend/tests/integration/scheduling/test_schedule_routes.py::test_wi041_c2_the_schedule_gives_the_longest_check_the_operator_allows` (the setting at 14, not the default) |
| C3, C4 | `schedule-page.test.tsx`: "C3, C4 (UX-057): says the operator's range limit before anything is sent, and writes each chosen date out" (a limit of 14; the limit is part of each field's description) |
| C5 | `frontend/e2e/schedule.spec.ts`: "WI-041 C5 (UX-057): a check's badge stays on its title's first line, however long the title" (phone project) |
| C6 | `schedule-page.test.tsx`, "leaving with unsaved changes (WI-041 C6, UX-070)": asks before following the link and Stay keeps the changes; does not ask again by itself once the changes are saved; follows the link at once when nothing is unsaved; asks the browser to confirm closing the tab only while changes are unsaved |

Mutations, each run and caught: six before the review; after it, four more: counting a paused channel as switched on (C1 fails), writing the limit as 31 (C3 fails), dropping the reset of the question after a save (the "does not ask again" test fails), and letting the title row wrap (the C5 browser test fails on the phone).

Pages: before in the session's scratch folder, after in `frontend/screenshots/schedule-*` (the new scenes `-no-channels` and `-leaving`), looked at on the phone and the desktop, light and dark.

A second user: `max_check_days` is the server's setting, the same for everyone; nothing else in the API changed.

Review:

- change-reviewer: the question came back by itself after a save (fixed: it is reset during render once nothing is unsaved); C2 and C3 proved only the default of 31 (fixed: both use 14); C1 was not tested with paused channels (fixed); C5 lived only in the screenshot spec, which `make browser-test` skips (moved to `schedule.spec.ts`); the date fields' names shadowed the form's (renamed); a comment told the history of the change (shortened).
- ux-reviewer: the limit was not read with the fields (fixed: it sits above them and is part of each field's description); the Settings link was told apart by colour only (underlined); the question had no description for a screen reader (added). The time fields' locale and the title breaking inside a date are recorded as UX-106 and UX-107.
- Not a problem: `beforeunload` sets no `returnValue`; `preventDefault` is what current browsers read, and the text is never shown.

Not verified: iOS Safari does not show a prompt on `beforeunload`, so closing the tab there is not guarded; this was read from its documented behaviour, not tried on a device.

## Follow-ups

- UX-106: the time fields in the page's form, if the owner wants pickers after all.
- UX-107: keep each date in a check's title whole.
- Guarding the other ways off the page (navigation, Back) if watching people use NT2W shows edits being lost.
