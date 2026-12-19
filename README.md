# worktree-supervisor

Run several Claude Code sessions in one repository at the same time, without them stepping on each other. Workers change code in their own worktrees. One supervisor session merges what is finished.

```
worker terminal  ->  ../wt-app-login   ->  /wt:done  \
worker terminal  ->  ../wt-app-search  ->  /wt:done   ->  supervisor: /wt:status, /wt:merge  ->  main
main checkout: guarded, only the supervisor changes it
```

## What it adds

Claude Code can already create a worktree and keep a session inside it. This plugin adds the rules around that:

- **A guard on the main checkout.** Edits there are denied. A shell command that changes files there is reported to Claude, also from a session that was never in a worktree.
- **An explicit "done".** `/wt:done` commits, takes the default branch into the branch, runs your checks and records the commit. Nothing unrecorded is merged or removed.
- **A merge that looks first.** Branches are merged one at a time. A worktree with a busy or waiting session is left alone. A conflict stops the run and is yours to decide.
- **An early warning.** `/wt:status` names the files that more than one worktree changed.
- **No re-merging of merged work.** A branch whose changes are already in the default branch as a squash or rebase merge is removed instead. The GitHub preset also asks for its pull request.
- **No conflicts from generated files.** Files you mark as owned by the main checkout are regenerated after each merge and committed separately.

## Install

Run this inside the repository you want to work in:

```sh
claude plugin marketplace add baranacikgoz/worktree-supervisor
claude plugin install wt@worktree-supervisor --scope local
```

Use `--scope local` for yourself or `--scope project` for everyone in the repository. Do not install it for your user: its worktree hook and guard would then apply to every repository.

Then, in a supervisor session, ask `/wt:setup` to prepare the repository (local files and dependencies for new worktrees, generated files, review criteria). The settings are described in [plugins/wt/adapters/README.md](plugins/wt/adapters/README.md).

## Use

| Terminal | Start with | Does |
|---|---|---|
| Worker, as many as you like | `claude` | Works in a worktree, ends with `/wt:done` |
| Supervisor | `WT_SUPERVISOR=1 claude` | `/wt:status`, `/wt:merge`, push when you say so |

A shell alias keeps the supervisor at hand: `alias claude-sup='WT_SUPERVISOR=1 claude'`.

## Requirements

macOS or Linux, Git, Python 3.9 or newer, Claude Code. Windows is not supported. No other packages are needed.

## Limits

- The guard is a safety net against mistakes, not a sandbox. It does not see what a background command writes later, ignored files, or a command that writes and commits in one go.
- When Claude Code itself removes a worktree (leaving a session and choosing to remove it), the branch stays until the next `/wt:merge`, which deletes it if nothing would be lost.
- Claude Code does not clean up the worktrees of subagents that a plugin hook created. `/wt:done` followed by `/wt:merge` removes them like any other.

## Develop

```sh
python3 -m unittest discover -s tests
claude --plugin-dir plugins/wt
```

MIT license.
