# UX findings

The memory of the interface. Every problem noticed in the UI, by a review or by a person using it, is written here so that the next session starts from it. A coding agent remembers nothing between sessions; this file is how one iteration tells the next what to improve.

- Add a row with `/ux-review`, or by hand. The owner's own words are the best wording.
- Describe what the user experiences, not the fix: "On a phone the search field is hidden behind the keyboard", not "add padding".
- A UI work item starts by reading the Open rows for the pages it touches, and ends by updating them.
- Rows are never deleted. `UX-` numbers are never reused.

**Severity** (Nielsen's scale): **4** blocks a key task or loses data · **3** major: the task is hard, or many users will hit it · **2** minor: an annoyance with an easy workaround · **1** cosmetic. A reviewer's rating is provisional; the owner's is final.
Severity 4 and 3 are fixed before the work item that found them is called done, or the owner accepts them explicitly. Severity 2 and 1 wait here until a work item touches that page.

**Status:** Open · Fixed (WI-NNN) · Won't fix (reason) · Duplicate of UX-NNN.

**Source:** review (the `ux-reviewer` agent) · owner · user · test (an automated accessibility or end-to-end check).

| ID | Date | Page or area · width | What the user experiences | Sev. | Source | Touches (principle, task, heuristic or WCAG) | Evidence (screenshot) | Status |
|---|---|---|---|---|---|---|---|---|
| UX-001 | 2026-12-08 | Reading text (home sample) · desktop | An English line of a summary holds about 84 characters, not about 65: the measure was set in `ch`, the width of "0", which is wider than an average letter | 2 | review | Principle 3; visual direction | `frontend/screenshots/home-desktop-light-top.png` | Fixed (WI-004): measure per script, 28 em English, 35 em Chinese |
| UX-002 | 2026-12-08 | Route error page · both | The error page says the same thing three times and asks the user to tell an administrator without giving them anything to quote | 2 | review | Heuristic: help users recognise, diagnose and recover from errors; principle 4 | From code (no screenshot) | Fixed (WI-004): one statement each, with the server's reference when there is one |
| UX-003 | 2026-12-08 | Navigation, Account · both | With the Account menu open, the Account tab looks unchanged, so it is unclear which control the menu belongs to | 1 | review | Heuristic: visibility of system status | `frontend/screenshots/account-menu-phone-light.png` | Fixed (WI-004): the tab is highlighted while its menu is open |
| UX-004 | 2026-12-08 | Empty state · both | The empty state's title looks like a heading but is not one, so moving by headings skips it; it was also set lighter than the less important heading below it | 1 | review | WCAG 1.3.1; principle 6 | `frontend/screenshots/home-phone-light-top.png` | Fixed (WI-004): a second-level heading, semibold |
| UX-005 | 2026-12-08 | Empty state · phone | The empty state is a dashed, framed box that fills about 40% of the first screen, the only framed thing on a typographic page | 1 | review | Principle 6 | `frontend/screenshots/home-phone-light-top.png` | Fixed (WI-004): frame removed |
| UX-006 | 2026-12-08 | Page shell · phone | The product name appears nowhere on a phone; a person arriving from a chat notification sees only "Feed" or the page's title, and mobile browsers often hide the tab title | 1 | review | Principle 8 (nothing hidden on a small screen), against principle 1 (nothing pushes the content down) | `frontend/screenshots/home-phone-light-top.png` | Open: the two principles pull apart; the owner to choose |
