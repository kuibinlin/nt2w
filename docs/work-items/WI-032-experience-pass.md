# WI-032: The key tasks are walked at phone and desktop widths, and the four key journeys work there by keyboard and screen reader

- **Status:** In progress
- **Milestone:** M6 (slice 4a, "Experience pass")
- **Requirements:** §12 Interface (every task at phone and desktop width; WCAG 2.2 AA; every state shown); AC-33
- **Spec sections:** §12, §13 (AC-33); `docs/ux/design-brief.md` (key tasks T1 to T9, principles)
- **Depends on:** every page built in M1 to M6 (WI-004 to WI-029) · no open decision

## Outcome

On a 320 px phone and a 1440 px desktop, a person signs in, reads a summary, searches and jumps to the moment, and follows a channel, using only the keyboard if they wish, and a screen reader announces each field, error and result. Each key task T1 to T9 has a recorded result against its target, and no severity 3 or 4 finding is left open.

## In scope

- **AC-33 as a browser test.** The four key journeys of AC-33 (sign in, read a summary, search and jump to the moment, follow a channel) run end to end at 320 px, 375 px and 1440 px. No page in them scrolls sideways at 320 px.
- **The 320 px check covers every page.** Today `shell.spec.ts` C8 leaves out Login, Request an account, Change password, the three Admin pages and Search with results.
- **A keyboard pass on Search and every form.** The forms are sign-in, request an account, change password, follow a channel, the two Schedule forms, add a destination, Settings, and the administrator's new account. Each is reached and used by keyboard alone, in a sensible order, with focus always visible. Enter submits it. After a refusal, focus goes to the first wrong field.
- **A screen-reader pass on the same pages, automated where possible.** Every field has a name. An error is tied to its field (`aria-describedby`, `aria-invalid`). Results, saved states and refusals are announced through a live region. These are checked with Playwright's accessibility tree, not by eye.
- **A walk of T1 to T9 at both widths**, from screenshots, with the `ux-reviewer` agent. The result of each task against its target is recorded under Evidence. New problems become rows in `docs/ux/findings.md`.
- **Fixing what blocks a target or a journey:**
  - every severity 3 and 4 finding the walk or the passes find;
  - UX-064, where Search loses the expanded places on back, which breaks T2's target "back returns to the same place".
- **A one-page script for watching three to five people use NT2W:** `docs/ux/usability-session.md`, with the tasks to give them, what to watch for, and where to write it down.

## Out of scope

- **Watching the people.** The owner does it with the script, after this item. Their notes become findings.
- **A manual VoiceOver walk.** It is offered to the owner as part of the same session; the automated pass here does not replace it.
- **Severity 1 and 2 findings on the set-up pages and the chat message** go to the next item, WI-033 (set-up and message polish). They are UX-018, 022, 054, 057, 070, 071, 073, 074, 075, 077 and 078.
- **The owner's design choices** also go to WI-033, asked at most three at a time with screenshots:
  - UX-006: the product name on a phone;
  - UX-008 and UX-021: row menus or visible buttons;
  - UX-033: a summary preview in All videos;
  - UX-076: the first sync's burst of messages.
- **The follow limit** (20 follows per account per hour, decided by the owner on 2026-12-10) is its own fix item.
- **The benchmark on this Mac and the provisional SLOs** belong to M6 slice 5, now that OD-01 is answered for now.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-33 | The key journeys complete at phone and desktop widths; no page scrolls sideways at 320 px | end-to-end | `e2e/journeys.spec.ts`: each journey from the Login page to its end, in the phone project at 320 px and 375 px and in the desktop project; after each navigation, `scrollWidth - clientWidth` is 0 at 320 px |
| C1 | Every page, signed in, signed out and administrator, fits 320 px | end-to-end | `shell.spec.ts` C8 extended to the pages it leaves out, with results on Search and an open account menu |
| C2 | Search and every form can be used by keyboard alone: a sensible order, focus visible, Enter submits, focus goes to the first wrong field after a refusal | end-to-end | `e2e/keyboard.spec.ts`: Tab through each form with no mouse; check the focus order and the visible focus outline; submit with Enter; force a refusal and check where focus lands |
| C3 | A screen reader is told each field's name, each error and each result | end-to-end | `e2e/keyboard.spec.ts` or `e2e/screen-reader.spec.ts`: accessible names and descriptions from Playwright's accessibility tree; the live region's text after a search, a save and a refusal |
| C4 | Each key task T1 to T9 is recorded against its target, at both widths | manual | Screenshots of each task at 375 px and 1440 px (`make screenshots`), reviewed by `ux-reviewer`; the verdict for each task is under Evidence |
| C5 | No severity 3 or 4 finding is open when the item is handed over, unless the owner accepts it | review | `docs/ux/findings.md`: each new row is fixed in this item or accepted by the owner |
| C6 | UX-064: back from a video returns Search with the same places expanded, at the same scroll position | end-to-end | `search.spec.ts`: expand a result, open a video, go back; the places stay expanded and the scroll position is kept |

Failure cases to test: bad input (each form's refusal, by keyboard) · a signed-out visit (the journeys start at the Login page) · long text and Chinese text at 320 px (from `library-seed.sql`).

## Interface

- **Key tasks:** T1 to T9, all of them. T9, the chat message, is judged from the message text in tests; nothing is sent to a real platform.
- **States to check on each journey:** loading, empty, still processing, error, success, long text, Chinese text.
- **Open findings this addresses:** UX-064. New severity 3 and 4 findings come from the walk.

## Approach

- **Browser tests in the pinned Playwright image**, through `make browser-test`, against the throwaway stack and its made-up content. Nothing is installed on the host.
- **AC-33 gets its own spec file**, so that the criterion has one place.
- **The keyboard and screen-reader checks use Playwright's own tools**, keyboard presses and the accessibility tree. No new dependency is needed.
- **The walk follows the design brief's order of effort:** Video details, Search, Feed, status messages, following a channel, the message, then the set-up pages and Admin.
- **Fixes stay small and local to the page.** A fix that would change the brief, or a choice the brief leaves open, is asked of the owner, at most three questions at a time.

## Steps

1. Extend C8 to every page at 320 px (C1). Fix any page that overflows.
2. Write `journeys.spec.ts` for AC-33. Fix what breaks a journey.
3. Write the keyboard checks (C2) and the screen-reader checks (C3), form by form. Fix each form as it fails.
4. Fix UX-064 with its test (C6).
5. Take screenshots of T1 to T9 at both widths and run `ux-reviewer` (C4). Record the verdicts, add rows to `findings.md`, and fix severity 3 and 4 (C5).
6. Write `docs/ux/usability-session.md`.
7. `/done-check`.

## Progress

2026-12-10: drafted.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change; `make browser-test` passes
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
