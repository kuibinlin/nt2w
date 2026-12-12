---
name: tidy-check
description: Review one area of the NT2W repository for whether it is correct, complete and cleanly organised, and report before changing anything. Use this when the user asks "is X cleanly organised?", "check that X is correct", "does X cover everything?", "does X need updating?" or "what would you tidy here?" about a folder, a configuration file, the ignore files, the settings, the documents or `.claude/`. Not for reviewing a change (use done-check) or a page (use ux-review).
argument-hint: "[the folder, file or topic to review]"
---

# Tidy check

A file is right or wrong only against what reads it. A recommendation made from the file alone is often wrong in a detail the owner then has to catch: the test that "does not exist" does, the setting that "is missing" is there under another name. So this review looks first, reports second and changes last.

Area: $ARGUMENTS

## 1. Find what uses it

For each file in the area, find its reader: the tool, the Makefile target, the Dockerfile line, the test, the hook, the setting on GitHub. Read the reader as well as the file. A setting that lives outside the repository (a ruleset, a merge option) is read with a read-only command, not assumed.

## 2. Check each claim before making it

- **"Nothing checks this."** Search the tests and scripts first, without leaving out a folder because it shares the area's name.
- **"This is missing."** Look for it under another name and in another place.
- **"This entry is dead."** Show the command that proves it.
- **Measure where it is cheap:** `git check-ignore -v`, `git status --ignored`, `uv lock --check`, `docker build --check`, a test build, a run of the one test.

## 3. Report, and change nothing yet

- **What is already right**, in a few lines, so the owner knows it was looked at.
- **What is worth changing:** where, the gap, the proposed change. A gap has a consequence: something breaks, leaks, misleads a reader or will drift. Taste alone is not a finding.
- **What is not worth changing**, when the owner might expect it, with the reason.
- **One recommendation for each open choice,** and at most three questions.
- **What was not checked.**

End by asking whether to make the changes. Name any that touch CI or `.claude/`: those need the owner's yes.

## 4. When the owner agrees

- A new branch from an up-to-date `main`. Size the work by the table in `CLAUDE.md` (How much process).
- **Each change comes with its proof:** the same output before and after for a reorganisation, or a test that fails without the change.
- **Use the skill the change belongs to:** `/spec-change` for the specification, `/adr` for a decision, `/dependency` for a version.
- **Records of the past stay as written.** An accepted ADR is amended with a dated section; a finished work item is not rewritten to match a rename.
- **Leave alone what was right.**
- `make check`, then `/done-check` sized to the change.
