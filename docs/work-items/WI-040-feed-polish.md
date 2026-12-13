# WI-040: In the Feed, "Watch on YouTube" is a link a thumb can hit, and each overview says a machine wrote it

- **Status:** In review
- **Milestone:** M6 (release readiness: interface polish)
- **Requirements:** FR-12 (the feed), FR-11 (summaries)
- **Spec sections:** §7, §8, §11
- **Depends on:** WI-018 (the Feed)

## Outcome

On a phone, "Watch on YouTube" in each Feed item is a link in the link colour, 44 px tall, so a person who taps to watch lands on YouTube and not on the NT2W page by a near miss. Each overview in the Feed (and the Videos page, which shares the item) starts with "Machine-written summary:", as Search and the video page already say, so nobody takes it for the video's own description.

Approved by the owner's plan of 2026-12-13 (the Feed slice, fourth of five pieces).

## In scope

- **UX-093.** The link in `video-list-item.tsx`: link colour, at least 44 px tall below the `md` width, 24 px from it.
- **UX-094.** A muted "Machine-written summary:" before each overview's preview, in the interface's language, inside the preview's clamped paragraph so that it costs no extra line.

## Out of scope

- The video page and Search, which already say the summary was written by a machine.
- The chat message (WI-033 decided its wording).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | At 375 px, "Watch on YouTube" in a Feed item is at least 44 px tall and opens YouTube in a new tab | end-to-end | Measures the link in the phone project |
| C2 | Each overview in the Feed is introduced as machine-written; the label is in English (`lang="en"`) and the overview keeps its own language | component | Vitest on the Feed |
| C3 | A video still being processed shows its state, with no label | component | Vitest |

## Interface

- Key tasks: T1 (scan the feed), the phone's "tap to watch".
- States: summary (English, Chinese) · still processing · long title.
- Findings addressed: UX-093, UX-094.

## Approach

The label is a span at the start of the clamped paragraph, the overview a span with its own `lang`, so a Chinese overview keeps its glyphs and the label reads first to a screen reader. The link keeps its place below the overview, above the item's whole-item link.

## Steps

1. Tests (C2, C3, then C1 in the browser), then the item.
2. Screenshots, browser test, findings, `/done-check`.

## Progress

2026-12-13: started from the owner's plan; built, reviewed, in review.

## Done checklist

- [x] Every criterion has a passing test
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after
- [x] Nothing unlisted was added
- [x] Independent review done (change, UX); findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-13, on this branch.

- **Checks.** `make check`: exit 0; 1,711 backend and 266 frontend tests passed (run before the last commit, which changed one component test, a comment and the browser test; after it, the frontend checks passed again: format, lint, types, 266 tests). `make browser-test`, after the last change: 201 passed, 27 skipped, none failed. `make screenshots`: 69 passed.
- **Criteria.** C1: `frontend/e2e/library.spec.ts`, "WI-040 C1, C2 (UX-093, UX-094)", which measures the link at 44 px or more in the phone project and 24 px or more on desktop. C2: `frontend/src/features/library/video-lists.test.tsx`, "WI-040 C2 (UX-094)", and the same browser test. C3: the "shows how far a video without a summary has come (T4)" test, which now also finds no label.
- **Tests first.** The C2 component test failed before the change.
- **Mutations**, each failing a test: no label; the label without `lang`; the label outside the overview's paragraph; the overview before the label.
- **Screenshots** (`frontend/screenshots/`, not committed): `feed-{phone,desktop}-{light,dark}-list.png`. Before, kept for this review: the same scenes from the run of WI-039, with grey 24 px "Watch on YouTube" and no label.
- **Reviews.**
  - Change: ready after small fixes, all applied: the label is checked to come first, by what a person reads, not by a class name; the docstring reflowed; the comment no longer claims the same words as Search; the browser test names both criteria and picks the phone by its project.
  - UX: UX-093 and UX-094 resolved. Three notes at severity 1, kept as costs of the fix: the label takes about a third of a preview's first line on a phone; the 44 px band shows a little less per screen; the same fact is worded three ways (Feed, Search, the video page).
- **Not verified.** Colour contrast measured by a tool beyond axe in the browser test; 200% zoom.

## Follow-ups

- **One wording for "written by a machine".** The Feed says "Machine-written summary:", Search "(written by a machine)", the video page "Written by a machine from the transcript; it may contain errors." Worth making one, the next time those pages are touched.
