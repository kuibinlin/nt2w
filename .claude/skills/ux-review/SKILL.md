---
name: ux-review
description: Review how an N2Watch page or task feels to use and record what should improve, so that the next session starts from it. Takes screenshots, runs the ux-reviewer agent, and writes the outcome into docs/ux/findings.md. Use this when the user says a page feels off, confusing, ugly, slow or cramped, shares feedback about the interface in their own words, asks "how can this page be better?" or "what should we improve next?", and after any visible UI change before it is handed over.
argument-hint: "[page or task, e.g. search, feed, T2; or the owner's feedback in their own words]"
---

# UX review

The interface gets better only if each session knows what the last one learned. A coding agent remembers nothing between sessions, so the learning has to live in a file: `docs/ux/findings.md`. This skill is how things get into that file and out of it.

Subject: $ARGUMENTS

## If the owner is giving feedback

When the argument is something the owner noticed while using the product ("search results are hard to scan on my phone"), record it first, before analysing it:

1. Add a row to `docs/ux/findings.md` with the next `UX-` number, today's date, the page, **the owner's words unchanged**, source `owner`, and the principle or key task from `docs/ux/design-brief.md` it touches.
2. Ask the owner for the severity if it is not obvious from what they said; their rating is final.
3. Then, if useful, continue with a review of that page to see what else is behind it.

## Reviewing a page or task

1. **Read the target.** `docs/ux/design-brief.md` (principles, key tasks and targets) and the Open rows in `docs/ux/findings.md` for this page.
2. **Look at it.** With the application running, take screenshots of the page at phone width (about 375 px) and desktop width (about 1440 px), in the states that matter for the task: with data, empty, loading or processing, and an error. Add dark mode if colours changed. Use the project's screenshot command once the Commands section of `CLAUDE.md` lists one. If the application cannot run yet, say so and review from the code only.
3. **Walk the key task yourself** from the screenshots and count the actions against the target in the brief.
4. **Get an independent view.** Start the `ux-reviewer` agent with the page or task, the screenshot paths and the files involved. It has not seen how the page was built, which is what makes its reading useful.
5. **Weigh the findings.** Check each against the screenshots. Drop what is not a real problem for a person; a reviewer asked to find problems always finds some.
6. **Record.** For each finding that stands, add a row to `docs/ux/findings.md`. For open rows the reviewer reports as fixed, confirm on the screenshot and set them to Fixed with the work item.
7. **Decide what happens now.**
   - Severity 4 and 3 found in the work in progress are fixed before it is handed over, or the owner explicitly accepts them.
   - Severity 2 and 1 stay in the file until a work item touches that page. Do not start polishing things nobody asked for.
8. **Report to the owner:** the key task result against its target, the findings by severity, what was fixed, and a before-and-after screenshot for anything that changed visibly.

## Choosing what to improve next

When asked what to improve, do not invent ideas. Read `docs/ux/findings.md` and the brief, and propose: the open severity 4 and 3 rows first; then the key task furthest from its target; then clusters of minor findings on one page that could be cleared together. Small items can be done as fixes; anything larger becomes a work item.

## When the brief is wrong

If a finding shows that a principle or a target in the brief is wrong, or that the brief is silent on something that keeps coming up, propose the change to the owner. The brief should stay one page.
