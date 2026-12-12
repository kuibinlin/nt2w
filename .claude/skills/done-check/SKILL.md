---
name: done-check
description: Verify an NT2W work item or fix before it is handed to the owner, by running the checks, proving each acceptance criterion, re-reading the change for readability, getting an independent review sized to the risk, and noting what the work taught. Use this before saying anything is done, complete, finished or ready to merge, before opening a pull request, and whenever the user asks "is it done?", "can we merge?" or "check WI-NNN".
argument-hint: "[WI-NNN, or a one-line description of a fix]"
---

# Done check

"Done" here means proven, with the proof written down. Code written by an agent can look finished and not be; the defence is to run the checks and read their output before saying so.

Subject: $ARGUMENTS (if empty, the work item In progress on the current branch).

Scale this to the change. For a **small fix** (no change in behaviour), steps 2 and 8 are enough. For a **fix** (a bug or a piece of UI polish), do steps 1 to 4, one reviewer, and 8. A **work item** gets everything.

## 1. Re-read what was asked

Open the work item. Compare the change with its outcome and scope: `git diff main` (which includes uncommitted work) plus new files from `git status`. Tidying of touched code is fine in its own commit; a feature nobody asked for is not.

## 2. Run the checks and read the output

Run the check commands from the Commands section of `CLAUDE.md`, now, after the last change. Record the command and its result line in the work item's Evidence. A failing or skipped check is reported as failing or skipped.

## 3. Prove each criterion

For every criterion the work item claims, name the test that proves it and confirm it passes; where it is cheap, confirm it fails without the change. A fix starts from a test that reproduces the bug. Write the test's path and name into `docs/traceability.md` for numbered `AC-` criteria. A check done by hand gets a dated note saying what was done and seen.

## 4. Read your own change as a newcomer

Before asking anyone else: read each changed file once, top to bottom, against `.claude/rules/code-style.md`. Remove what a reader does not need: a helper with one caller that hides one line, an option nothing uses, a comment that repeats the code, a defensive branch for something that cannot happen, a duplicate of an existing helper. Then run step 2 again.

For a visible UI change, look at the page as well: screenshots at phone and desktop widths, as `.claude/rules/ui-ux.md` describes.

## 5. Independent review, sized to the risk

Reviewers run in a fresh context so that they are not anchored on your reasoning. Start only the ones the change calls for, in parallel.

| The change | Reviewer |
|---|---|
| Any work item or fix | `change-reviewer`: does it do what was asked, would the tests notice, can a newcomer read it |
| Touches accounts, sessions, the access rule, routes or queries returning user data, webhooks, subprocess calls, prompts, secrets | add `security-reviewer` |
| Touches jobs, the queue, workers, the scheduler, retries or a pipeline stage | add `reliability-reviewer` |
| Changes what a page looks like or how a task flows | add `ux-reviewer` (through `/ux-review`, which also records findings) |

Check each finding against the code before acting on it. Fix what is real and re-run step 2. Do not add abstraction, options or tests for impossible cases because a reviewer mentioned them. List in Evidence what was found, what was fixed, and what was judged not a problem and why.

## 6. The checklist

Go through the Done checklist at the end of the work item, line by line. If what was built differs from the specification, stop and raise it: either the code changes or the specification does (`/spec-change`), and the owner decides which.

## 7. What did this teach?

Look back over the session for anything that should make the next one easier, and propose **at most three** changes to the owner. Often there are none.

- A correction the owner had to make twice, or a mistake a rule would have prevented → a line added to, or removed from, `CLAUDE.md` or a file in `.claude/rules/`.
- A rule that got in the way, or that the code has outgrown → delete or soften it. Removing a line is as good as adding one.
- A check that was done by hand and could be a test, a lint rule or a hook.
- A step that was repeated and could be a command in `CLAUDE.md` or a skill.

The owner accepts or rejects each; apply only what is accepted. Leftover work goes to the work item's Follow-ups, and UI observations to `docs/ux/findings.md`.

## 8. Hand over

Set the work item's Status to **In review** and report to the owner: what was delivered, the evidence, what the reviewers found, the lessons proposed, and anything not verified, stated plainly. Commit, push and open a pull request when the owner asks: a one-line title and an empty description (`CLAUDE.md`, Writing in this repository).

**After the owner has merged it**, `/merged` cleans up the branch and sets the work item and its roadmap row to Done.

## When the item closes a milestone

Check the milestone's exit gate in `docs/roadmap.md`: every criterion and gate check listed for it has evidence in `docs/traceability.md`, the full suite passes on the main branch, and no decision it needed is still Open.
