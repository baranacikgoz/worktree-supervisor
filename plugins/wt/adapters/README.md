# Repository settings

Both files are optional. A repository without them still gets worktrees, the guard and gated merges.

## `.worktreeinclude`

Gitignored files and folders that every new worktree needs, in `.gitignore` syntax. Only what git ignores is copied, with copy on write where the file system supports it.

## `.claude/wt.json`

| Key | Type | Meaning |
|---|---|---|
| `mainOwned` | list of git glob patterns | Committed generated files that only the main checkout changes. The guard ignores them, and a merge run commits them after regenerating |
| `afterMerge` | list of shell commands | Run in the main checkout after each merge. A failure stops the run |
| `afterCreate` | list of shell commands | Run in each new worktree. `WT_MAIN`, `WT_DIR` and `WT_PLUGIN` are set |
| `mergedElsewhere` | list of shell commands | Asked about a branch with commits the default branch lacks. Exit 0 with one line of evidence means the work is delivered and the branch is deleted, exit 1 means no. `WT_MAIN`, `WT_DEFAULT`, `WT_BRANCH`, `WT_TIP` and `WT_PLUGIN` are set |
| `env` | map of strings | Environment of the git commands and of the commands above |
| `review` | path | Design criteria `/wt:done` has a second agent check the branch against |

Commands in this file run without a permission prompt, like any script of the repository. Read it before trusting a repository you did not write.

A file in `mainOwned` also needs this line in `.gitattributes`, so a merge keeps the current branch's copy instead of conflicting:

```
<pattern> merge=main-owned -diff
```

The plugin defines the `main-owned` merge driver in each clone.

## Presets

Copy the keys you need. Lists from several presets are joined.

| Preset | Also needs |
|---|---|
| `graphify.json` | the `.gitattributes` line for its pattern. graphify's own git hooks must skip linked worktrees (current versions do, check `.git/hooks/post-commit`) |
| `node.json` | `node_modules/` in `.worktreeinclude` |
| `github.json` | the GitHub CLI, signed in. For repositories that merge through pull requests |
