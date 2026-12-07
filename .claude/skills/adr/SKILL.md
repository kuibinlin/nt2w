---
name: adr
description: Record an N2Watch architecture decision as an ADR and close the matching open decision. Use this whenever the owner decides something the specification leaves open or marks as proposed or recommended, whenever a choice would change the stack, a dependency, the data model, a security property, the service layout or a requirement's behaviour, and when the user says "decide", "let's go with", "record this decision" or names an OD-NN item.
argument-hint: "[OD-NN or a short statement of the decision]"
---

# Architecture decision record

The specification separates what the owner confirmed from what is only recommended, and `docs/open-decisions.md` lists what is still undecided. An ADR is how an item moves from undecided to decided, with the reason kept. Without it, the next session cannot tell a deliberate choice from an accident.

Decision: $ARGUMENTS

## When an ADR is warranted

Write one when there were real alternatives and the choice is hard to reverse or others will build on it: technology or library selection, data model shape, service boundaries, security or privacy behaviour, a policy the spec left TBD, or departing from the spec.

Do not write one for:

- **confirming a default the specification already proposes.** Mark the row in `docs/open-decisions.md` as `Confirmed` with the date; that is enough.
- local choices such as naming, a private helper or the order of two steps.

## Steps

1. **Decide who decides.** The owner makes the decision. Your part is to lay out the options with evidence and a recommendation. If the owner has not chosen yet, present the options and stop here.
2. **Gather the evidence** the decision rests on: the spec sections, measurements, test results, upstream documentation checked today. Say what was not verified.
3. **Number it.** Take the next number after the highest in `docs/adr/`. Copy `docs/adr/0000-template.md` to `docs/adr/NNNN-short-title.md`.
4. **Write it short.** Context, the options actually considered with a line for and against each, the decision as a statement of fact, the consequences including what is now ruled out, and what observation would reopen it. One page is the target.
5. **Status.** `Proposed` until the owner says yes in this conversation; then `Accepted` with the date. Never mark an ADR Accepted on your own judgment.
6. **Update the registers.** In `docs/open-decisions.md`, set the row to `Decided (ADR-NNNN)`. Unblock the roadmap slices that waited on it.
7. **Update the specification** if the decision changes what it says, using the `spec-change` skill. Until then the accepted ADR is what counts.

## Changing a decision

An accepted ADR is not edited to say something else. Write a new ADR that supersedes it, set the old one's status to `Superseded by ADR-NNNN`, and link both ways.
