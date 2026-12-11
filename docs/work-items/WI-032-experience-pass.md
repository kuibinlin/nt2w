# WI-032: The key tasks are walked at phone and desktop widths, and the four key journeys work there by keyboard and screen reader

- **Status:** Done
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

2026-12-10: drafted, then built on `wi-032-experience-pass`. Every step is done; what remains is `/done-check` and the owner's review. The screen-reader checks (C3) live in `e2e/keyboard.spec.ts` beside the keyboard checks, since each form is walked once for both. No page overflowed at 320 px and no journey broke; the keyboard pass found that after a refusal from the server focus stayed on the button, in seven forms (fixed; the review found the seventh, Settings). The walk found one severity 3 problem, a summary that failed for good shown as "Writing the summary" for ever (UX-091, fixed), and eleven of severity 1 and 2 (UX-092 to UX-102), left open under Follow-ups.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change; `make browser-test` passes
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

**On a real phone** (2026-12-11, the owner, the stack on the owner's Mac reached over the phone's hotspot, in plain HTTP for the test): every check passed. The Feed's first video decides without scrolling (T1); a search result opens YouTube just before the words, and going back returns to the same results at the same place (T2); a Chinese phrase typed with the phone's Chinese keyboard searches correctly; the three video tabs switch, a time in Timestamped starts there, and Copy pastes into Notes (T5); a channel link shared from the YouTube app is followed and shows its first sync (T3); no field zooms the page; with the keyboard open the field and its button stay visible and Go submits; nothing sits under the notch, the status bar or the home bar, and the menu is in reach of a thumb; dark mode and landscape read well; no tap target too small or too close to another. Not tried then: approving an account on the phone, and VoiceOver.

**AC-33.** `frontend/e2e/journeys.spec.ts`: the four journeys at 320 px and 375 px (phone project) and 1440 px (desktop project), each checking that nothing scrolls sideways after every navigation: 13 passed, 12 skipped (each test runs only in the project of its width).

**C1.** `frontend/e2e/shell.spec.ts` C8 now covers Search with results and with Chinese, the three video tabs, a long and a queued video, the three Admin pages, Change password, the not-found page and the open account menu, plus a signed-out test of Login and Request an account. Each waits for the page's content before it measures (after a client-side navigation, for a visible element of it, since the network may be idle before the page has asked for anything): a 400 px block injected into the page made it fail (Expected 0, Received 96).

**C2, C3.** `frontend/e2e/keyboard.spec.ts`, desktop: sign in, request an account, Search, follow a channel, the dates check, add a destination, Settings, change password and the administrator's new account: 10 passed. Each form is filled by Tab and typing, and at each stop the focus outline must be drawn (with the outline removed from `globals.css`, 9 of the 10 tests fail; the browser's own picker button in a date or time field is the one stop allowed its own focus box). Each form is then refused, and focus must land on the refused field with `aria-invalid` and the message as its accessible description. Follow a channel, the dates and add a destination are refused by the API, submitted from the button so that the cursor must come back; sign in is refused by the API through Enter; request an account, Settings, change password and the administrator's form are refused by the form's own checks. Search's result count is read from its live region. Without the fix in `f2604c7` the follow-channel test fails (focus stays on the button). The API's refusals of the other forms are checked by component tests (Vitest), which assert where the cursor lands: registration, the administrator's form, Channels, Notifications, both Schedule forms and Settings.

**C4.** `make screenshots` (69 passed), then two `ux-reviewer` passes over the screenshots and the code, light and dark:

| Task | Phone | Desktop | Why not Meets |
|---|---|---|---|
| T1 Scan what is new | Meets | Meets | |
| T2 Search, jump, come back | Meets | Meets | |
| T3 Follow a channel | Partly | Partly | A first sync that failed still says "Waiting for first sync" (UX-098) |
| T4 See how far a video has come | Partly | Partly | A failed video gives no reason (UX-092); a failed summary said "Writing the summary" for ever (UX-091, fixed) |
| T5 Read or copy a transcript | Meets | Meets | |
| T6 Add a destination and test it | Meets | Meets | |
| T7 Check past dates | Partly | Partly | The result does not lead to its videos, and the Feed shows only seven days (UX-099) |
| T8 Approve an account | Meets | Meets | Phone: the confirmation can be off screen (UX-101, severity 2) |
| T9 Decide from the chat message | Partly | (phone task) | The message gives no length (UX-100); UX-075 and UX-077 stay open for WI-033 |

**C5.** `docs/ux/findings.md`: UX-091 is the only new severity 3 row, fixed in `0a9b3b9` (the integration test `test_c4_the_processing_state_follows_the_transcript_the_job_and_the_summary` adds a failed summary job, and a newer queued one; component tests in `video-lists.test.tsx` and `video-details-page.test.tsx`, which fail without the change). After: `frontend/screenshots/video-phone-light-summary-failed.png`, `video-desktop-dark-summary-failed.png`, `feed-phone-light-end.png`. No severity 3 or 4 row is open.

**C6.** `frontend/e2e/search.spec.ts` "WI-032 C6 (UX-064)": expand a result's places, scroll to a video's link and open it, go back; the 20 places are still shown and the page is where it was. Search: 24 passed. A component test in `search-page.test.tsx` covers pressing Enter after a typed search, which used to drop the expanded places from the history entry; it fails without `0565617`.

**Checks after the last change.** `make check` (after the last change to the application code): backend 1639 passed, frontend 251 passed; format, lint, types and API types clean. After the last change, to `e2e/keyboard.spec.ts`: `make lint`, `make format-check` and `make types` clean; `make browser-test`: 199 passed, 27 skipped (each width-specific test runs in one project), exit 0. `make screenshots`: 69 passed. `make criteria`: only AC-09 has no test (the Mandarin check by hand).

**Reviews.**
- `security-reviewer` (the library query): no findings. The access rule is unchanged, the new subquery runs only for videos the person may see and returns only a status, and no error text reaches the API.
- `ux-reviewer` (the failed-summary state): it was drawn like a failed video in the Feed (red, the same triangle), though its transcript can be read (severity 2), and the notice did not say where the transcript was (severity 1). Both fixed in `bb43cb5`: grey, a pen-off icon, "ready to read in the other two tabs".
- `change-reviewer`: seven findings, all real and all fixed. Settings did not move the cursor to a field the API refused (`8aca167`). The focus check accepted any box shadow, which fields always have (`257191f`, `1111e01`). Some 320 px measures ran before a client-side page had its content (`257191f`). Enter after a typed search dropped the expanded places (`0565617`). A status named `job_status` beside `summary_job_status` (`3bc444c`). The C2 Evidence overstated what the browser tests force, and a placeholder stood in Evidence (both corrected here).

**Not verified.** The jump on a real phone and the YouTube app; a VoiceOver walk by a person (offered with `docs/ux/usability-session.md`); people using it (the owner's session, out of scope).

## Follow-ups

- **To WI-033 (set-up and message polish):** UX-098 (a failed first sync on Channels), UX-099 (a check's videos), UX-100 (the length in the chat message), UX-101 (approving on a phone), UX-102 (the token line), with the rows already listed under Out of scope.
- **To the next item that touches reading pages:** UX-093 ("Watch on YouTube" on a phone), UX-094 (the machine label in the Feed), UX-095 ("Overview" in a search excerpt), UX-096 (three tabs with one notice), UX-097 (line length on desktop).
- **UX-092, the reason a video failed,** needs the API to give one: a short, safe reason per error class. It needs its own item, and perhaps a question to the owner on which reasons a user may see.
