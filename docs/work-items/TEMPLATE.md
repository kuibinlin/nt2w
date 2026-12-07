# WI-NNN: <outcome, as a short statement>

- **Status:** Draft | Ready | In progress | In review | Done | Dropped
- **Milestone:** M1–M6
- **Requirements:** FR-…
- **Spec sections:** §…
- **Depends on:** WI-… · decisions OD-… (Decided or Confirmed)

## Outcome

One or two sentences: what a user, an administrator or an operator can do or see when this is finished that they could not before.

## In scope

- …

## Out of scope

- … (the neighbouring work this item leaves alone, and which slice owns it)

## Criteria and test plan

Numbered criteria from the specification (`AC-…`), release-gate checks, or criteria local to this item (C1, C2, …) written as statements that can be checked.

| Criterion | Statement | Test level (unit / integration / end-to-end / manual) | What the test does |
|---|---|---|---|
| | | | |

Failure cases to test: wrong user · duplicate · crash or interruption · bad or hostile input (delete those that do not apply).

## Interface (only for items with a page in them)

- Key tasks from `docs/ux/design-brief.md` this touches, and their targets:
- States to design: loading · empty · still processing · error · success · long text · Chinese text
- Open findings in `docs/ux/findings.md` this addresses: UX-…

## Approach

Short. The shape of the solution and the reasons, not the code. Note anything that needs an ADR.

## Steps

1. …

## Progress

Updated at the end of each session: what is done, what is next, anything surprising.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty (while ADR-0004 holds: in `0001_initial`; afterwards a new revision, run on a database that holds data)
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

Delete the lines that cannot apply to this item.

## Evidence

Commands run and their results; screenshots; reviewer findings and what was done about each.

## Follow-ups

Things noticed and deliberately not done here. Each becomes a roadmap slice, a row in `docs/ux/findings.md` or `docs/open-decisions.md`, or is dropped with a reason.
