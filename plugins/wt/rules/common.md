# Worktree rules (wt plugin)

- A worktree is a folder next to the repository, `../wt-<repo>-<task>`, on the branch `worktree-<task>`.
- A worktree that `/wt:done` has not recorded is unfinished, even when no session shows in it: never record it for another session, and never merge or remove it by hand.
- What exists once per machine (containers with fixed names, ports, local databases, a running dev server) belongs to one checkout: from a worktree do not start a second one or reuse another checkout's. Targeted tests may run in parallel.
