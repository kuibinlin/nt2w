---
name: work-item
description: Draft, size and start an N2Watch work item from the roadmap, with its requirements, acceptance criteria, scope limits and test plan, and get the owner's go-ahead before code is written. Use this whenever the user wants to start, plan, pick up, continue or break down a piece of the project ("let's start accounts", "what's next?", "plan the discovery slice", "begin M2"), and before writing production code for a roadmap slice that has no work item in Ready state. Not needed for small fixes, bug fixes or UI polish.
argument-hint: "[slice name from docs/roadmap.md, or WI-NNN]"
---

# Work item

A work item is one slice of the roadmap, small enough to review in one sitting, tied to the requirements it delivers. Writing it first keeps the work manageable: a session needs this one short document and the few specification sections it names.

Requested item: $ARGUMENTS

## 1. Choose the slice

- With an argument: find it in `docs/roadmap.md`, or open `docs/work-items/WI-NNN-*.md` if it exists and continue from its Status and its Progress note.
- Without one: propose the first slice in roadmap order that is not Done and not blocked, and say why earlier ones are skipped.

## 2. Check what blocks it

Read the slice's "Blocked by" column and the matching rows of `docs/open-decisions.md`.

- **Open:** stop and put the decision to the owner, with the options the specification gives and a recommendation. Record the answer with `/adr`. Building on a guess means rework.
- **Proposed:** the specification already suggests a default. Ask the owner whether to accept it. If yes, mark the row Confirmed with the date; that is all the paperwork a confirmed default needs.

## 3. Read what the slice needs

Start from the section map in `CLAUDE.md` and search the specification for the slice's `FR-` and `AC-` IDs; read those sections in full, plus any ADR that touches them. Read further when something is unclear. For a slice with a page in it, also read `docs/ux/design-brief.md` and the open rows for that page in `docs/ux/findings.md`.

## 4. Write the work item

Take the next free number (list `docs/work-items/`), copy `docs/work-items/TEMPLATE.md` to `docs/work-items/WI-NNN-short-name.md`, and fill it in. What makes a work item good:

- **The outcome is something a person can observe**, not a list of files.
- **A vertical slice where possible:** a thin path through page, API, data and test that works end to end, in preference to "all the tables" or "all the endpoints". Pure pieces with no user surface, such as the alignment code, are the exception.
- **Out of scope is as specific as in scope.** Name the neighbouring work and the slice that owns it.
- **Criteria.** Use the specification's numbered criteria where they exist. Where they do not (much of milestone 1), write a few criteria local to the item (C1, C2, …) as statements that can be checked, and include any release-gate checks from `docs/traceability.md` that the slice covers.
- **Each criterion has a planned test** at the lowest level that can prove it, plus the failure cases that matter (wrong user, duplicate, crash, bad input).
- **Steps are small**, and each leaves the tests passing.

## 5. Size it

A work item should be reviewable in one sitting; generated files, lockfiles and scaffolding do not count. Split it when it joins two outcomes with "and", when it would take more than a couple of sessions, or when a reviewer could not hold it in their head. Add the pieces to the roadmap.

## 6. The owner's go-ahead

The item is **Ready** when its requirements and criteria are listed, nothing it depends on is Open, scope and out of scope are written, and each criterion has a planned test. Show it to the owner and wait for approval; for a risky change (authentication, the access rule, job claiming, data migrations, anything that writes timestamps) walk the owner through the approach as well. Then set the roadmap row to "Drafted (WI-NNN)".

## 7. Doing the work

1. Work on a branch named `wi-NNN-short-name`. Set Status to In progress.
2. Explore first, confirm the plan still holds, then implement step by step, with the test for each step.
3. Stay with the outcome. Tidy the code you touch if it helps the reader, as a separate commit from the behaviour change. Bigger clean-ups and new ideas go under Follow-ups.
4. A question the specification does not answer becomes a row in `docs/open-decisions.md` when the answer would change behaviour, data, a dependency or security; ask the owner. Smaller choices are yours to make.
5. When a session ends before the item does, update its **Progress** note: what is done, what is next, anything surprising. The next session starts from that note.
6. Finish with `/done-check`.
