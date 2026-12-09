# WI-004: Every page sits in one shell, with navigation, light and dark tokens and shared states, checked for accessibility at phone and desktop widths

- **Status:** Done
- **Milestone:** M1 (roadmap M1, slice 4)
- **Requirements:** none directly; §11 (pages), §12, §17.1, §18.1; the design brief
- **Spec sections:** §11, §17.1, §18.1; `docs/ux/design-brief.md`; `.claude/rules/ui-ux.md`; `docs/process/sdlc.md` section 7
- **Depends on:** WI-001 (the frontend; this branch starts from `wi-001-walking-skeleton`, which is not merged yet) · decisions OD-26, OD-28, OD-29, OD-30, OD-31 (Confirmed 2026-12-07), ADR-0003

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

| Criterion | Statement | Test level | Test |
|---|---|---|---|
| C1 | Navigation shows Feed, Search, Channels and Account, in that order, under the same names at both widths; the Account menu holds Schedule, Notifications, Settings and Admin as links; the current page is marked with `aria-current="page"`, and on an account page the Account trigger is marked current | component + end-to-end | `frontend/src/features/shell/site-navigation.test.tsx` (order, current page, current section at `/schedule`); `frontend/e2e/shell.spec.ts` "C1" (menu items and all four addresses, both widths) |
| C2 | At phone width the navigation is a bar at the bottom whose items are at least 44 px tall; the end of the page is not hidden behind it, and a focused element is scrolled clear of it; at desktop width it is a sidebar beside the content | end-to-end | `e2e/shell.spec.ts`, both "C2" tests: bar position, item heights, last element above the bar, scroll padding at least the bar's height |
| C3 | Colours come from tokens with light and dark values that follow the system setting | end-to-end | `e2e/shell.spec.ts` "C3": background and text change with the colour scheme; contrast in each is C6 |
| C4 | The page is `lang="en"`; reading text is at least 16 px with a line of about 65 English or 35 Chinese characters; Chinese text carries its `lang` and gets a taller line height | end-to-end + manual | `e2e/shell.spec.ts` "C4": each paragraph's width against its own first 65 or 35 characters (within 10%, both bounds on a desktop); screenshots looked at |
| C5 | Loading says what is loading and is announced (`role="status"`); empty says what will appear, as a heading, and offers the action that fills it; error says what went wrong and what to do, and is announced (`role="alert"`) | component | `frontend/src/shared/ui/page-states.test.tsx`; the route error page in `frontend/src/app/error.test.tsx` |
| C6 | axe finds no violations of WCAG 2.0, 2.1 and 2.2 A and AA rules, including target size, on the home page and the not-found page and with the Account menu open, at 375 px and 1440 px, in light and dark | end-to-end | `e2e/accessibility.spec.ts`; asserts that `target-size` and `color-contrast` actually ran |
| C7 | From the keyboard: the first Tab reaches a skip link that moves focus to the content; every navigation item is reachable with a visible focus indicator; the Account menu opens, moves with the arrow keys and closes with Escape | end-to-end | `e2e/shell.spec.ts`, both "C7" tests |
| C8 | No horizontal scrolling at 320 px | end-to-end | `e2e/shell.spec.ts` "C8" |
| C9 | Under `prefers-reduced-motion: reduce` animations are switched off | end-to-end | `e2e/shell.spec.ts` "C9", both directions |
| C10 | `make screenshots` writes the home and not-found pages and the open menu at 375 px and 1440 px, light and dark, to a gitignored folder; `make browser-test` runs the browser tests; both use the Playwright image pinned by tag and digest and install nothing on the host | manual, dated | See Evidence |

Failure cases: the not-found page (a navigation entry whose page does not exist yet) and the route error page, which use the shared states.

## Interface

- Key tasks touched: none directly; every task inherits the navigation (brief: "Where it is used") and principle 1 (navigation never pushes content down).
- States: loading, empty and error as shared pieces; long text and Chinese text in the reading sample.
- Findings: UX-001 to UX-005 found and fixed here; UX-006 left open for the owner.

## Approach

- **One navigation, styled by width.** One component renders the list once; Tailwind classes make it a fixed bottom bar below `md` and a sidebar from `md` up. Nothing is duplicated or hidden by width. The Account menu is a shadcn/ui `DropdownMenu`, placed last so that it opens upwards in both layouts, and not modal (a modal Radix menu sets `aria-hidden` on the focusable skip link, which axe reported). The bar is exactly `--navigation-bar-height` (4 rem) tall above the safe area; the content's bottom padding and the page's scroll padding use the same token.
- **Tokens in `globals.css`.** The shadcn/ui neutral palette in OKLCH, `:root` for light and `@media (prefers-color-scheme: dark)` for dark, so no script and no flash; `dark:` in components follows the same media query. `--primary` is the one accent (a restrained blue, 6.6:1 on white, 9.9:1 for its dark value) for what can be pressed, and the focus ring; `--highlight` styles `<mark>`. Two values differ from shadcn/ui's for contrast: light `--muted-foreground` (0.52, was 4.3:1 on `--muted`) and light `--destructive` (0.54, was 4.49:1 at the alert's 90% opacity).
- **Fonts.** Named Latin system faces first (`-apple-system`, `BlinkMacSystemFont`, Segoe UI, Roboto, Noto Sans, Helvetica Neue, Arial), then named Simplified and Traditional Chinese faces, then `sans-serif`; `:lang(zh-Hant)` puts the Traditional faces first. Not `system-ui`: in the Playwright image it resolved to WenQuanYi Zen Hei, a Chinese face, which then set every English word in its Latin letters and one weight. That can happen on a real Linux desktop too.
- **Reading text.** The `text-reading` utility: 16 px, each child block at the measure of its language (28 em English, about 65 characters; 35 em Chinese, 35 characters), line height 1.65, 1.85 for Chinese. A `ch` measure gave English lines of about 84 characters (UX-001).
- **States wrap shadcn/ui.** `EmptyState` on `Empty` (no frame, title as an `h2`), `ErrorState` on `Alert`, `LoadingState` on `Spinner`, each with a small, fixed set of required props that makes the brief's rule (say what, offer the next action) the easy path. The route error page shows Next.js's error reference (digest) when there is one.
- **Browser checks in containers.** `scripts/browser-test.sh` builds the frontend image (the same one the stack runs), starts it on a private Docker network with a placeholder API address (the shell makes no API calls), and runs Playwright from `mcr.microsoft.com/playwright` pinned to the `@playwright/test` version, with `frontend/` mounted and the host user's id. No port is published, so it does not collide with a running stack. Screenshots are one screen each, at the top and at the end of each page: a full-page capture draws the phone's fixed bar in the middle of the page.
- **shadcn/ui and `cn`.** shadcn 4.24 rewrites every component's `cn` import to the npm package `cn` (shadcn's own); accepted rather than fought, so `pnpm exec shadcn add` works unchanged. `components.json` says so (`"utils": "cn"`).

## Steps

1. Work item (this file).
2. Dependencies, shadcn/ui configuration and components.
3. Tokens, fonts and the reading style.
4. Shared states with component tests.
5. Navigation and layout with component tests; home, not-found and error pages.
6. Playwright, axe, the script and the Makefile targets; the browser tests.
7. Screenshots looked at and fixed; reviews; evidence; records.

## Progress

2026-12-07 to 2026-12-08: built, reviewed (change and UX), review findings fixed, all checks pass. Handed over as In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, light and dark (no "before": the old page was an unstyled placeholder)
- [x] Dependencies added are pinned and recorded; all are listed in the spec or `docs/process/sdlc.md`, or are what the shadcn/ui CLI installs, except jsdom (needed by Testing Library) and `cn` (see Approach)
- [x] No secret, credential or transcript text in logs, fixtures or commits (the reading sample is synthetic)
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All on macOS (Apple Silicon) with Rancher Desktop's Docker engine.

- **`make check`** (2026-12-08 00:20 +08, after the last code change): exit 0. Ruff "15 files already formatted", "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken"; mypy "Success: no issues found in 15 source files"; Prettier "All matched files use Prettier code style!"; ESLint and `tsc` silent; pytest "14 passed"; Vitest "Test Files 5 passed (5), Tests 21 passed (21)".
- **`make browser-test`** (2026-12-08, after the last code change): exit 0, "Running 30 tests using 4 workers … 3 skipped, 27 passed". The three skips are width-specific tests in the other project (C2 phone, C2 desktop, C8).
- **The tests notice regressions** (2026-12-08): with the reduced-motion rule and the phone's bottom padding removed, `make browser-test` failed C2 (phone) and C9 (both widths), 3 failed. With the menu modal, axe failed (`aria-hidden-focus`). The new C2 scroll-padding assertion was not run against the old code; by arithmetic it fails there (56 px against a 65 px bar).
- **C10, `make screenshots`** (2026-12-08): exit 0, "12 passed"; 20 files in `frontend/screenshots/` (ignored by git, `git status` clean): `home-{phone,desktop}-{light,dark}-{top,end}.png`, `not-found-{phone,desktop}-{light,dark}-{top,end}.png`, `account-menu-{phone,desktop}-{light,dark}.png`. Nothing installed on the host: Chromium comes from `mcr.microsoft.com/playwright:v1.65.2-noble@sha256:d25b33f3…`; the test runner from `frontend/node_modules`.
- **Looked at** (2026-12-08), every screenshot above at both widths and themes: alignment, hierarchy, overflow, the bar clearing the end of the page, the menu opening upwards and highlighting its tab, Chinese rendering through the fallback (WenQuanYi Zen Hei in the image), English and Chinese line lengths. What looking found and what changed: the Latin face (see Approach, Fonts); full-page phone captures drawing the bar mid-page (now one screen each). The loading and error states were looked at once on a scratch page (not committed) in both themes and widths: axe then found the light destructive text at 4.49:1, fixed in the token.
- **C4 manual**: in `home-desktop-light-top.png` the English sample's first line holds 66 characters ("Singapore … over the") and the Chinese sample's 35.

### Independent review

Two reviewers, fresh context, 2026-12-08.

`change-reviewer`: "ready after small fixes". Every finding was checked against the code and was real; all fixed:

- **The bar is 65 px, not the 3.5 rem the padding assumed**, so a focused element could stop about 9 px behind it. Now one token, `--navigation-bar-height`, sets the bar and both paddings; C2 compares the scroll padding with the measured bar.
- **The route error page had no test.** `frontend/src/app/error.test.tsx` now checks the alert, the reference and that "Try again" calls `retry`.
- **On an account page nothing carried `aria-current`** (the items that do are not in the page while the menu is closed). The trigger now has `aria-current="true"`; a component test at `/schedule`.
- **Two assertions could never fail**: a "PingFang SC" check that every element passes (removed; the fallback is shown by the screenshots), and only the first menu item's address checked (now all four).
- **Readability**: the navigation's doc comment sat above an interface, not the component (moved); two lines needed a reason (`aria-label={undefined}` on the spinner; the inner outline on menu items), now commented. The work item's 1.8 line height corrected to 1.85.

`ux-reviewer`: six findings, recorded as UX-001 to UX-006 in `docs/ux/findings.md`. Fixed: English line length (UX-001), the error page repeating itself with nothing to quote (UX-002), the Account tab unchanged while its menu is open (UX-003), the empty-state title not a heading (UX-004), the framed empty state (UX-005). Left open for the owner: no product name on a phone (UX-006), because showing it pushes content down (principle 1) and hiding it hides something on a small screen (principle 8).

Also found and fixed on the way: the pre-commit hook ran Prettier from the repository root without the frontend's ignore file and rewrote `pnpm-lock.yaml` on the first commit that staged it (a WI-001 defect); the Prettier Tailwind plugin did not know the token classes and sorted them as unknown.

## Not verified

- Real devices: Safari and WebKit, iOS and Android, a notched phone's safe areas, and the macOS and Windows system fonts (PingFang, Segoe UI, Microsoft YaHei). Only Chromium in the Playwright image was used, with its Liberation Sans and WenQuanYi Zen Hei. Line lengths may differ by a few characters with other faces.
- A person tabbing through by hand, and 200% browser zoom (reflow is tested at 320 px, the equivalent width).
- The route error page in a running app (no page throws yet); it is covered by the component test only.
- CI: the browser tests are not in the workflow (see Follow-ups).

## Follow-ups

- **Owner to decide:** run `make browser-test` in CI (needs Docker on the runner, as the stack test does). A CI change, so proposed rather than made.
- **Owner to decide:** UX-006, the product name on a phone.
- M1 slice 5 (accounts): the signed-in user and "Sign out" in the Account menu. M1 slice 6 (roles): show Admin only to administrators (`site-navigation.tsx` marks the line).
- The search slice: a match is shown by colour alone (`--highlight` on `<mark>`); decide whether it also needs weight or an underline ("colour is never the only signal").
- `cn` is before 1.0; watch its releases alongside shadcn's.
- `EmptyState`'s title is always an `h2`; a view that nests it deeper will need the level passed in.
