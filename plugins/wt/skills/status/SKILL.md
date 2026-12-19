---
description: Show every worktree of this repository with its branch state, open Claude sessions, files changed in more than one place and what a merge would do now. Read only. Use before merging or when asked what the parallel sessions are doing.
---

Write to the user in the language they use.

Run `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/wt.py" status` from the repository (main checkout or any worktree) and show its output unchanged.

Then add at most three plain sentences: which worktrees are ready to merge, which wait and why, and which shared files need a decision before merging.
