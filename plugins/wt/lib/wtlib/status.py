"""Read-only overview: branch state, live sessions, files changed in more than one place, merge plan."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from . import git, merge, sessions
from .config import ConfigError


def ahead_behind(cwd, base, ref):
    result = git.run(cwd, "rev-list", "--left-right", "--count", f"{base}...{ref}")
    if result.returncode != 0:
        return 0, 0
    behind, ahead = result.stdout.split()
    return int(ahead), int(behind)


def touched_files(path, base) -> set:
    files = set(git.changed_files(path))
    fork = git.run(path, "merge-base", base, "HEAD")
    if fork.returncode == 0:
        committed = git.output(path, "diff", "--name-only", "-z", fork.stdout.strip(), "HEAD")
        files.update(name for name in committed.split("\0") if name)
    return files


def session_state(live, tree, present) -> str:
    if not present:
        return "folder missing"
    inside = sessions.inside(live, tree.path, tree.lock)
    if inside:
        return ", ".join(f"{session.name}: {session.status}" for session in inside)
    return "none (stale lock)" if tree.lock is not None and live is not None else "none"


def table(header, rows) -> str:
    widths = [max(len(str(row[index])) for row in [header, *rows]) for index in range(len(header))]
    return "\n".join(
        "  ".join(str(cell).ljust(width) for cell, width in zip(row, widths)).rstrip()
        for row in [header, *rows]
    )


def report(workspace) -> None:
    live = sessions.live()
    main_changes = git.changed_files(workspace.main)
    print(f"main checkout: {workspace.main}")
    print(f"  branch {workspace.branch}, uncommitted files: {len(main_changes)}")
    if git.succeeds(workspace.main, "rev-parse", "--verify", "--quiet", f"origin/{workspace.branch}"):
        ahead, behind = ahead_behind(workspace.main, f"origin/{workspace.branch}", workspace.branch)
        print(f"  against origin: {ahead} ahead, {behind} behind")
    for session in sessions.inside(live, workspace.main):
        print(f"  session in the main checkout: {session.name} ({session.status})")
    if live is None:
        print("  warning: the open sessions cannot be read (claude agents --json failed)")

    rows, touched = [], defaultdict(list)
    for tree in git.worktrees(workspace.main):
        present = tree.path.is_dir()
        branch = tree.branch or "detached"
        ahead, behind = ahead_behind(tree.path if present else workspace.main, workspace.branch, tree.branch or "HEAD")
        dirty = len(git.changed_files(tree.path)) if present else 0
        rows.append((tree.path.name, branch, ahead, behind, dirty, session_state(live, tree, present)))
        for name in touched_files(tree.path, workspace.branch) if present else ():
            touched[name].append(tree.path.name)
    for name in main_changes:
        touched[name].append(f"{workspace.branch} (uncommitted)")

    if not rows:
        print("no linked worktree")
        return
    print()
    print(table(("worktree", "branch", "ahead", "behind", "dirty", "session"), rows))
    print()
    overlap = {name: places for name, places in touched.items() if len(places) > 1}
    if overlap:
        print("files changed in more than one place (conflict risk):")
        for name, places in sorted(overlap.items()):
            print(f"  {name}: {', '.join(places)}")
    else:
        print("no file is changed in more than one place")
    print()
    print("what /wt:merge would do now:")
    for action in merge.plan(workspace):
        print(f"  {action.describe()}")


def main_command(arguments) -> int:
    try:
        report(merge.Workspace.open(Path.cwd()))
    except (merge.MergeError, ConfigError, git.GitError) as error:
        print(f"wt: {error}", file=sys.stderr)
        return 1
    return 0
