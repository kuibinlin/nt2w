# WI-041: Schedule says when there is nothing to check, writes chosen dates as the page does, shows the range limit first, and asks before unsaved changes are lost

- **Status:** In progress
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
| C5 | A check's badge stays on its title's line on a phone, however long the title | end-to-end | The screenshot spec's checks scene; the badge's top within the title's first line |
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

2026-12-13: started from the owner's plan.

## Done checklist

- [ ] Every criterion has a passing test
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after
- [ ] Nothing unlisted was added
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (change, UX); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
