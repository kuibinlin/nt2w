# WI-004: Every page sits in one shell, with navigation, light and dark tokens and shared states, checked for accessibility at phone and desktop widths

- **Status:** In progress
- **Milestone:** M1 (roadmap M1, slice 4)
- **Requirements:** none directly; §11 (pages), §12, §17.1, §18.1; the design brief
- **Spec sections:** §11, §17.1, §18.1; `docs/ux/design-brief.md`; `.claude/rules/ui-ux.md`; `docs/process/sdlc.md` section 7
- **Depends on:** WI-001 (the frontend) · decisions OD-26, OD-28, OD-29, OD-30, OD-31 (Confirmed 2026-12-07), ADR-0003

## Outcome

Whoever builds the next page writes only its content: the shell gives it navigation that works on a phone and a desktop, light and dark colours that follow the system, type that reads well in English and Chinese, and ready-made loading, empty and error states. `make screenshots` shows any page at phone and desktop widths in both themes, and `make browser-test` checks the shell with axe (WCAG 2.2 AA and target size), the keyboard and reflow, in a real browser.

## In scope

- The root layout: a skip link, the navigation and one content column at reading width.
- Navigation from the design brief: Feed, Search and Channels, then an Account menu with Schedule, Notifications, Settings and Admin. A bar at the bottom on a phone, a sidebar on a desktop; the same items, order and names. The current page is marked.
- Theme tokens (shadcn/ui neutral, one restrained accent, a search-highlight token), light and dark following the system, system fonts with a Chinese fallback, a reading-text style, reduced motion.
- Shared states as reusable pieces: loading, empty, error. A not-found page and a route error page built from them.
- The placeholder home page becomes the empty Feed, with a short reading sample in English and Chinese so that the type and the Chinese font fallback can be seen.
- shadcn/ui set up to write to `src/shared/ui` (ADR-0003), with the components the shell uses.
- `make screenshots` and `make browser-test`, running Playwright from the official image pinned by tag and digest against the frontend image; nothing installed on the host.

## Out of scope

- Login, logout, the signed-in user's name in the Account menu and a sign-out item: accounts and sessions (M1 slice 5).
- Hiding Admin from users who are not administrators, and the Admin page: roles and administration (M1 slice 6).
- The real Feed, Search, Channels, Video details, Schedule, Notifications and Settings pages: M2 to M5. Until then their navigation entries lead to the not-found page.
- Data fetching, TanStack Query, forms (React Hook Form, Zod): the first slice that needs them.
- A theme switch: the brief says light and dark follow the system.
- Running the browser tests in CI: a CI change, proposed to the owner at hand-over.

## Criteria and test plan

All criteria are local to this item.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | Navigation shows Feed, Search, Channels and Account, in that order, under the same names at both widths; the Account menu holds Schedule, Notifications, Settings and Admin as links; the current page is marked with `aria-current="page"` | component + end-to-end | `src/shared/ui/…` nav test by role and name; `e2e/shell.spec.ts` opens the menu at both widths |
| C2 | At phone width the navigation is a bar at the bottom whose items are at least 44 px tall, and the end of the page is not hidden behind it; at desktop width it is a sidebar beside the content | end-to-end | `e2e/shell.spec.ts` measures the bar, the items and the last element of the page |
| C3 | Colours come from tokens with light and dark values that follow the system setting | end-to-end | `e2e/shell.spec.ts` reads the page background under light and dark colour schemes |
| C4 | The page is `lang="en"`; reading text is at least 16 px with a line of at most about 65 Latin characters; Chinese text carries its `lang` and gets a taller line height | end-to-end + manual | `e2e/shell.spec.ts` reads computed styles; screenshots looked at |
| C5 | Loading says what is loading and is announced (`role="status"`); empty says what will appear and offers the action that fills it; error says what went wrong and what to do, and is announced (`role="alert"`) | component | `src/shared/ui/*-state.test.tsx` by role and visible text |
| C6 | axe finds no violations of WCAG 2.0, 2.1 and 2.2 A and AA rules, including target size, on the home page and the not-found page, at 375 px and 1440 px, in light and dark | end-to-end | `e2e/accessibility.spec.ts` with `@axe-core/playwright`; asserts that `target-size` and `color-contrast` actually ran |
| C7 | From the keyboard: the first Tab reaches a skip link that moves focus to the content; every navigation item is reachable with a visible focus indicator; the Account menu opens and is navigable with the keyboard | end-to-end + manual | `e2e/shell.spec.ts`; tabbed through once by hand on the screenshots |
| C8 | No horizontal scrolling at 320 px | end-to-end | `e2e/shell.spec.ts` compares scroll and client widths |
| C9 | Under `prefers-reduced-motion: reduce` animations are switched off | end-to-end | `e2e/shell.spec.ts` reads the menu's animation duration |
| C10 | `make screenshots` writes the home and not-found pages at 375 px and 1440 px, light and dark, to a gitignored folder; `make browser-test` runs C1 to C4 and C6 to C9 in a browser; both use the Playwright image pinned by tag and digest and install nothing on the host | manual, dated | Both commands run from the worktree; files listed; `git status` clean |

Failure cases: the not-found page (a navigation entry whose page does not exist yet) and the route error page, which use the shared states.

## Interface

- Key tasks touched: none directly; every task inherits the navigation (brief: "Where it is used") and principle 1 (navigation never pushes content down).
- States: loading, empty and error as shared pieces; long text and Chinese text in the reading sample.
- Open findings in `docs/ux/findings.md`: none.

## Approach

- **One navigation, styled by width.** One component renders the list once; Tailwind classes make it a fixed bottom bar below `md` and a sidebar from `md` up. Nothing is duplicated or hidden by width. The Account menu is a shadcn/ui `DropdownMenu`, placed last so that it opens upwards in both layouts.
- **Tokens in `globals.css`.** The shadcn/ui neutral palette in OKLCH, `:root` for light and `@media (prefers-color-scheme: dark)` for dark, so no script and no flash; `dark:` in components follows the same media query. `--primary` is the one accent (a restrained blue) for what can be pressed, with `--highlight` for `<mark>`. The font stack is a Latin system face, then named Simplified and Traditional Chinese system faces, then `sans-serif`; `:lang(zh-Hant)` puts the Traditional faces first. A `text-reading` utility sets 16 px, 65 ch and line height 1.65, 1.8 for Chinese.
- **States wrap shadcn/ui.** `EmptyState` on `Empty`, `ErrorState` on `Alert`, `LoadingState` on `Spinner`, each with a small, fixed set of props that makes the brief's rule (say what, offer the next action) the easy path.
- **Browser checks in containers.** A script builds the frontend image (the same one the stack runs), starts it on a private Docker network with a placeholder API address (the shell makes no API calls), and runs Playwright from `mcr.microsoft.com/playwright` pinned to the `@playwright/test` version, with the frontend folder mounted. No port is published, so it does not collide with a running stack.

## Steps

1. Work item (this file).
2. Dependencies, shadcn/ui configuration and components, `cn` helper.
3. Tokens, fonts and the reading style.
4. Shared states with component tests.
5. Navigation and layout with component tests; home, not-found and error pages.
6. Playwright, axe, the script and the Makefile targets; the browser tests.
7. Screenshots looked at and fixed; evidence; records (baseline, `CLAUDE.md` Commands line, roadmap status).

## Progress

2026-12-07: started.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check)
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, light and dark, before and after
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
