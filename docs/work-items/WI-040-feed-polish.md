# WI-040: In the Feed, "Watch on YouTube" is a link a thumb can hit, and each overview says a machine wrote it

- **Status:** In progress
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

2026-12-13: started from the owner's plan.

## Done checklist

- [ ] Every criterion has a passing test
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after
- [ ] Nothing unlisted was added
- [ ] Independent review done (change, UX); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
