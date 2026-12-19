---
description: Finish the work of the current worktree. Commits, takes the default branch into the branch, runs the repository's checks and records the worktree as finished. Never merges into the default branch and never pushes. Use when the work in a worktree is complete.
---

Write to the user in the language they use.

Apply the steps below to every linked worktree this session created or changed, in this repository and in others. A linked worktree is one where `git rev-parse --git-dir` differs from `git rev-parse --git-common-dir`. If there is none, stop and say so.

1. Commit the intended changes on the branch, in the repository's commit message style (look at `git log`). Leave unrelated files alone.
2. Take the latest default branch into the branch with `git merge --no-edit <default branch>`. Resolve conflicts so that the intent of both sides survives, and commit. If an intent is unclear, stop and ask.
3. Read `.claude/wt.json` of the main checkout. If it sets `review` and the branch changed code, have one subagent that did not write the code review the design. Give it the worktree path, the command `git diff <default branch>...HEAD` and the criteria file named by `review`. Do not give it your reasoning or your conclusion. It reports only real violations, with file and line. Verify each finding in the code, fix the ones that hold and commit. Say in the report which ones you did not fix, and why.
4. Run the repository's checks as its CLAUDE.md describes them. Fix what this change broke. Report what it did not cause.
5. Only when the branch is committed and no failure caused by this change is left, run `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/wt.py" done <worktree path>`. `/wt:merge` takes only what this records. A later commit needs `/wt:done` again.
6. Report in three to five plain sentences: the branch, what changed and why, the result of the review and the checks, and that the branch is ready for the supervisor to merge with `/wt:merge`.

Do not push, merge into the default branch or delete the worktree.
