# Documents

What each document in `docs/` is for and when to open it. How to work in this repository is in [`CLAUDE.md`](../CLAUDE.md).

## What to build

- [`NT2W_Production_Spec_v0.5.md`](NT2W_Production_Spec_v0.5.md): the specification, what the product must do. It wins over a work item; an accepted ADR wins over it. Change it only through `/spec-change`.
- [`roadmap.md`](roadmap.md): the milestones, their slices in order, and each slice's status. Open it to find the next piece of work.
- [`work-items/`](work-items/README.md): one file per slice, with its criteria, scope, test plan and evidence. Open the current one before working on it.
- [`traceability.md`](traceability.md): the test that proves each acceptance criterion and gate check. Open it to find the proof, or to record it.

## What is decided

- [`open-decisions.md`](open-decisions.md): every question the specification leaves open, and whether it is decided. Open it before starting work a decision may block.
- [`adr/`](adr/README.md): one record per decision that is hard to reverse, with its reasons. Open it to learn why something is as it is.

## How we work

- [`process/sdlc.md`](process/sdlc.md): why the process is as it is; the test strategy, security baseline and tooling. The day-to-day rules are in `CLAUDE.md` and `.claude/`.

## How to run and operate

- [`operations/setup.md`](operations/setup.md): from a clean host to a running instance reached over HTTPS.
- [`operations/backup-and-restore.md`](operations/backup-and-restore.md): what holds the data, how it is backed up, and how to restore it.
- [`operations/benchmark.md`](operations/benchmark.md): how fast NT2W is on the host, and the SLOs set from it; [`operations/load-test-results.md`](operations/load-test-results.md): what `make load-test` measured on synthetic data.

## Releases and dependencies

- [`dependency-baseline.md`](dependency-baseline.md): every direct dependency at its exact version, and where that version was checked. Open it before adding or changing one (`/dependency`).
- [`release/version-manifest.md`](release/version-manifest.md): every pinned version. **Generated** by `make version-manifest`; never edit it by hand.
- [`release/licence-review.md`](release/licence-review.md): what needs attention before distribution under the AGPL-3.0.

## Interface

- [`ux/design-brief.md`](ux/design-brief.md): what a better interface means, its key tasks and principles. Open it before changing a page.
- [`ux/findings.md`](ux/findings.md): every problem noticed in the interface. Read the Open rows for a page before changing it.
- [`ux/usability-session.md`](ux/usability-session.md): how to run a session watching people use NT2W.

**Records.** Accepted ADRs and finished work items are records: never deleted, and not rewritten to match later changes. A change of mind is a new ADR; new work is a new work item. In `open-decisions.md` and `ux/findings.md`, rows are never deleted. IDs (`FR-`, `AC-`, `OD-`, `WI-`, `UX-`, ADR numbers) are never renumbered or reused.
