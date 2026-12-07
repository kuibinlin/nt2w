# Work items

One file per piece of work: `WI-NNN-short-name.md`, created from `TEMPLATE.md` with the `/work-item` skill when a slice of `../roadmap.md` is about to start. Numbers run in order of creation and are never reused.

A work item is short on purpose. It names the requirements and acceptance criteria it delivers, says what is in and out of scope, plans a test for each criterion, and ends with the evidence that it is done. It is the only planning document a working session needs to load, together with the specification sections it names.

**States:** Draft → Ready (owner has approved) → In progress → In review → Done. An item can also be Dropped, with the reason.

- Ready is defined in `../process/sdlc.md`; Done is the checklist at the end of the template.
- `/done-check` hands an item over as In review; it becomes Done when the owner has merged it.
- A finished work item is kept as the record of what was built and how it was verified; do not delete it.

There is no index to maintain: list this folder, and see `../roadmap.md` for the state of each slice.

Small fixes, bug fixes and UI polish do not need a work item (see "How much process" in `../../CLAUDE.md`).
