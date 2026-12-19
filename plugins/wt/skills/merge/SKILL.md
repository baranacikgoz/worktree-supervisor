---
description: Merge every worktree branch that /wt:done finished into the default branch, one at a time, regenerate the files the main checkout owns and remove the merged worktrees, also the ones whose work reached the default branch through a pull request. Use in the supervisor session when asked to merge or clean up the parallel work.
---

Write to the user in the language they use.

Run the subcommands below. Never rewrite the merge loop by hand. If the user names a branch, pass it to both subcommands, so that no other branch is touched.

1. `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/wt.py" merge list [branch]`
   - Read only. It prints what `run` would do for each `worktree-*` branch, and the commands `.claude/wt.json` runs after a merge.
   - `will remove:` names why nothing would be lost. Such a branch is deleted without a merge, and needs no `/wt:done`.
   - A branch skipped as not finished needs `/wt:done` in the session that works on it. Never record it for that session, and never merge or remove that worktree by hand.
   - When several sessions have finished, run `/wt:status` first.

2. `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/wt.py" merge run [branch]`
   - Must run from the main checkout on the default branch, else it refuses.
   - It handles the eligible branches one at a time and removes each merged worktree and its local branch. With an idle session inside, the branch is merged and the worktree stays: close that session and run again. A `left alone:` line means something was not deleted on purpose: tell the user and never force the removal.
   - What git, its hooks and the configured commands print goes to the log file the script names. Read it after `run` ends or stops, and tell the user about errors and warnings: a failing hook does not stop the merge and shows only there.
   - A merge conflict stops the script and leaves the repository in the middle of the merge. **Do not resolve it on your own.** Ask the user how to proceed. After the conflict is resolved and committed, run again.
   - It never pushes. Pushing is a separate step, after a look at `git log`.
