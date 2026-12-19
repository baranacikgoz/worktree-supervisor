---
description: Prepare a repository for parallel worktrees with the wt plugin, writing .worktreeinclude, .claude/wt.json and .gitattributes after the user agrees. Use once per repository, or when new worktrees lack local files or dependencies.
---

Write to the user in the language they use.

The settings, their meaning and the ready made presets are in `${CLAUDE_PLUGIN_ROOT}/adapters/README.md`. Read it first.

1. Look at the repository: ignored files a fresh checkout needs to run (environment files, local credentials), dependency folders, generated files that are committed (they conflict between branches), and the tools that generate them.
2. Show the user the files you would write and why each line is there. Write them only after the user agrees.
3. `.claude/wt.json` is read from the main checkout. A guarded session cannot edit that checkout, so make the changes in a worktree, or in a session started with `WT_SUPERVISOR=1`.
4. Tell the user how to open the supervisor terminal: `WT_SUPERVISOR=1 claude`.
