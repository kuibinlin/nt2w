# WI-033: The set-up pages and the chat message are polished, and the owner's four design choices are made

- **Status:** Draft
- **Milestone:** M6 (after the first release, if the owner prefers)
- **Requirements:** §12 Interface; FR-15, FR-16 (the chat message and its destinations)
- **Spec sections:** §9, §12; `docs/ux/design-brief.md`; ADR-0018 (one message per video)
- **Depends on:** WI-032 · no open decision

## Outcome

The findings WI-032 handed on are each fixed or closed with a reason, so that setting up channels, schedules, notifications and accounts, and reading a chat message, has no known rough edge left.

## In scope

- **Severity 1 and 2 findings on the set-up pages and the chat message** (WI-032, Out of scope and Follow-ups): UX-018, 022, 054, 057, 070, 071, 073, 074, 075, 077, 078, 098, 099, 100, 101 and 102.
- **The owner's design choices**, asked at most three at a time, with screenshots:
  - UX-006: the product name on a phone;
  - UX-008 and UX-021: row menus or visible buttons;
  - UX-033: a summary preview in All videos;
  - UX-076: the first sync's burst of messages (ADR-0018 decides the policy).

## Out of scope

- **The reading pages' findings** UX-093 to UX-097: the next item that touches those pages (WI-032, Follow-ups).
- **UX-092, the reason a video failed:** it needs a reason from the API, so it is its own item.
- **Watching people use NT2W:** the owner, with `docs/ux/usability-session.md`.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | Each finding in scope is Fixed or closed with a reason in `docs/ux/findings.md` | manual + component | A component test for each fixed state; before-and-after screenshots at 375 px and 1440 px |
| C2 | Each design choice is the owner's, recorded in its finding | manual | The question, the screenshots shown and the answer, dated |
| C3 | A change to the chat message keeps within each platform's limits | unit | `backend/tests/unit/notifications/test_message.py` and `test_credentials_and_limits.py` |
| C4 | No page loses what it had: the browser tests and axe pass at both widths | end-to-end | `make browser-test` |

## Interface

- Key tasks: T3 (follow a channel), T6 (get notified somewhere), T7 (check a specific day), T8 (approve a new account), T9 (act on a notification, on a phone).
- Open findings addressed: those listed under In scope.

## Approach

To be written when the owner approves this item: read each finding's row and screenshot, group the fixes by page, and ask the design questions first, because two of them change the layout of lists.

## Progress

2026-12-12: drafted from WI-032's hand-over, so that the number it names has a file. Not yet approved.
