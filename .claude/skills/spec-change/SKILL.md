---
name: spec-change
description: Change the N2Watch specification safely, keeping requirement and acceptance-criterion numbers stable, the revision history current and the roadmap, traceability table and open-decisions register in step. Use this for every edit to N2Watch_Production_Spec_v0.5.md, however small, including adding or rewording a requirement or acceptance criterion, settling a TBD after a decision, correcting a version in the dependency baseline, and whenever code and specification are found to disagree.
argument-hint: "[what should change and why]"
---

# Changing the specification

`N2Watch_Production_Spec_v0.5.md` is the source of truth for what N2Watch does. Work items, tests and reviewers all quote it by ID and section number. An unannounced edit, or a renumbered requirement, breaks those references without anyone noticing, which is why changes go through these steps.

Requested change: $ARGUMENTS

## Before editing

1. **Say what changes and why**, in two or three sentences, and what triggered it: an owner decision (name the ADR), evidence from implementation, or an error in the text.
2. **Know whose call it is.** Recording a decision the owner has already taken, or correcting the text against evidence, needs no further question (owner's decision, 2026-12-07): make the edit and list it at hand-over. Anything that changes what the product must do is the owner's decision first.
3. **Find what refers to the affected text:** search the spec, `docs/` and `.claude/` for the `FR-`, `AC-` and `§` references involved.

## Rules while editing

- **IDs are permanent.** Never renumber or reuse `FR-`, `AC-` or `OD-` numbers. A new requirement or criterion takes the next free number, even if it belongs with earlier ones. A withdrawn one stays in place, marked "Withdrawn" with the reason.
- **Section numbers are stable too.** Add new material as a subsection or a new last section before the revision history; do not insert a section that shifts the others.
- **Keep the status labels honest.** The spec distinguishes Confirmed, Recommended, Proposed and TBD. Only an owner decision turns something into Confirmed.
- **Do not present a guess as a fact.** Version numbers, measured figures and upstream behaviour are written only after checking the source, with what was not verified stated, as the existing text does.
- **Match the document's style:** British spelling, short declarative sentences, requirement IDs in the existing form.
- **A new requirement comes with at least one acceptance criterion**, or it cannot be shown to be met.

## After editing

1. Add a line to the revision history (the last section): date, what changed, which ADR or work item caused it.
2. Check every cross-reference still points to the right place (`section 19.7`, `AC-27`, and so on).
3. Bring the registers into line: `docs/traceability.md` (new or changed criteria, milestone, coverage notes), `docs/open-decisions.md`, `docs/roadmap.md`, and any Ready or In progress work item that quoted the old text.
4. If a rule in `CLAUDE.md` or `.claude/rules/` restated the changed text, update it.
5. Keep the spec change in its own commit, in the same pull request as the code it goes with, so that the history shows when the requirement moved.

## Version and file name

The file name carries the version. Do not rename the file or raise the version number on your own; ask the owner when a set of changes should become a new version, because every reference to the file name would have to change with it.
