"""The record that a worktree's work is finished: the commit it ended on.

The record lives in the worktree's git directory, so it goes away with the worktree. It holds only
while that commit is the HEAD of the worktree. A merge run merges or removes nothing without it.
"""
from __future__ import annotations

import sys

from . import git

RECORD = "wt-done"


class DoneError(Exception):
    pass


def recorded(worktree):
    """The recorded commit when it is still the HEAD, else None."""
    directory = git.git_dir(worktree)
    if directory is None or not (directory / RECORD).is_file():
        return None
    head = git.output(worktree, "rev-parse", "HEAD")
    return head if (directory / RECORD).read_text(encoding="utf-8").strip() == head else None


def record(worktree) -> str:
    directory = git.git_dir(worktree)
    if directory is None:
        raise DoneError(f"not a git worktree: {worktree}")
    if not git.is_linked_worktree(worktree):
        raise DoneError(f"not a linked worktree: {worktree}")
    if git.changed_files(worktree):
        raise DoneError(f"{worktree} has uncommitted changes, commit them first")
    head = git.output(worktree, "rev-parse", "HEAD")
    (directory / RECORD).write_text(head + "\n", encoding="utf-8")
    return head


def main_command(arguments) -> int:
    if len(arguments) != 1:
        print("usage: wt done <worktree>", file=sys.stderr)
        return 2
    try:
        head = record(arguments[0])
    except (DoneError, git.GitError) as error:
        print(f"wt: {error}", file=sys.stderr)
        return 1
    print(f"wt: recorded {head[:9]} as finished: {arguments[0]}")
    return 0
