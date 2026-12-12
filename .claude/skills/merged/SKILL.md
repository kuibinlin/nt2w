---
name: merged
description: Clean up after the owner has merged an NT2W pull request, by confirming the merge, bringing main up to date, deleting the branch and any finished worktree, and marking the work item Done. Use this when the user says "merged", "it's merged", "clean up the branch" or names a pull request that has just been merged.
argument-hint: "[pull request number; default: the one of the current branch]"
---

# After a merge

A merged branch left behind makes the state of the repository hard to read, and the next piece of work starts from an old `main`. The merge here is a squash, so git itself cannot tell that the branch is merged: the pull request is the proof, and step 2 is what makes deleting the branch safe.

Pull request: $ARGUMENTS (if empty, the one of the current branch).

## Steps

1. **Confirm the merge.** `gh pr view <number> --json state,headRefName,headRefOid,mergeCommit`. The state must be `MERGED`. If it is not, say so and stop.
2. **Check that nothing would be lost.** `git status --short` is empty, and the local branch's tip is the pull request's `headRefOid`. Uncommitted work, or a commit the pull request never had, is the owner's to decide about: report it and stop.
3. **Bring `main` up to date.** `git switch main`, then `git pull --ff-only`.
4. **Delete the branch.** `git branch -D <branch>`; `-d` refuses after a squash. GitHub deletes the remote branch on merge: `git fetch --prune` and check that it is gone. If it is still there, deleting it is a push, so ask the owner.
5. **Remove finished worktrees.** `git worktree list`. Remove one whose branch is merged, that no running agent uses and that holds no uncommitted work.
6. **Read the result.** The commit on `main` is one line, the pull request's title and its number (`git log -1 --format=%B`). `git branch -a` shows only what is still in use.
7. **Close the work item**, if there is one: its Status and its roadmap row become Done. `main` takes changes only by pull request, so this edit goes on the next branch, unless the owner wants it at once.
8. **Report** in a few lines: the commit on `main`, what was deleted, what remains, and anything left as it was found (a stack that is down, a program still running).

## Never

- Delete a branch whose pull request is not merged, or a worktree in use.
- Stop a program this session did not start.
