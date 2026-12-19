"""Merge every finished worktree-* branch into the default branch, one at a time.

A branch is handled only when its tree is clean, its current commit is recorded as finished
(done.py) and no Claude Code session is busy or waiting inside it. Each worktree is checked right
before the action on it, never from an earlier snapshot. A removal is never forced, so git refuses a
tree that holds changed or new files.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import done, git, sessions
from .config import Config, ConfigError

BRANCH_PREFIX = "worktree-"
LOG_FILE = "wt-merge.log"


class MergeError(Exception):
    pass


@dataclass(frozen=True)
class Workspace:
    main: Path
    branch: str
    config: Config

    @classmethod
    def open(cls, cwd) -> "Workspace":
        main = git.main_checkout(cwd)
        if main is None:
            raise MergeError("this is not a git repository")
        return cls(main=main, branch=git.default_branch(main), config=Config.load(main))

    @property
    def log(self) -> Path:
        return git.common_dir(self.main) / LOG_FILE

    def candidates(self, only=None) -> list:
        return [
            tree for tree in git.worktrees(self.main)
            if tree.branch and tree.branch.startswith(BRANCH_PREFIX) and only in (None, tree.branch)
        ]

    def run_logged(self, *args) -> bool:
        result = git.run(self.main, *args, env=self.config.environment())
        with self.log.open("a", encoding="utf-8", errors="surrogateescape") as log:
            log.write(f"$ git {' '.join(args)}\n{result.stdout}{result.stderr}")
        return result.returncode == 0

    def shell_logged(self, command) -> bool:
        with self.log.open("a", encoding="utf-8") as log:
            log.write(f"$ {command}\n")
            log.flush()
            return subprocess.run(
                command, shell=True, cwd=self.main, env=self.config.environment(),
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            ).returncode == 0


@dataclass(frozen=True)
class Action:
    """What a run does with one worktree. Each subclass is one answer."""

    tree: git.Worktree

    def describe(self) -> str:
        raise NotImplementedError

    def apply(self, workspace) -> bool:
        """Carry the action out. Returns whether anything changed."""
        raise NotImplementedError


@dataclass(frozen=True)
class Skip(Action):
    reason: str

    def describe(self) -> str:
        return f"skipped: {self.tree.branch}, {self.reason}"

    def apply(self, workspace) -> bool:
        print(self.describe())
        return False


class Merge(Action):
    def describe(self) -> str:
        return f"will merge: {self.tree.branch}"

    def apply(self, workspace) -> bool:
        tip = done.recorded(self.tree.path)
        if tip is None:
            # The recorded commit is merged, not the branch name: a newer commit has no record.
            print(f"left alone: {self.tree.branch} changed, run again")
            return False
        merge(workspace, self.tree, tip)
        self.follow_up(workspace)
        return True

    def follow_up(self, workspace) -> None:
        # The merge and the commands after it take time: check again before touching the worktree.
        after = classify(workspace, self.tree)
        if isinstance(after, Merge):
            print(f"left alone: {self.tree.branch} got new commits during the merge, run again")
        else:
            after.apply(workspace)


class MergeKeep(Merge):
    def describe(self) -> str:
        return f"will merge and keep the worktree (idle session inside): {self.tree.branch}"


class Remove(Action):
    def describe(self) -> str:
        return f"will remove: {self.tree.branch}"

    def apply(self, workspace) -> bool:
        print(f"=== removing {self.tree.branch} (nothing left to merge) ===")
        remove(workspace, self.tree)
        return True


def classify(workspace, tree) -> Action:
    if not tree.path.is_dir():
        return Skip(tree, f"its folder is missing: {tree.path}")
    if git.changed_files(tree.path):
        return Skip(tree, "the worktree has uncommitted changes")
    if done.recorded(tree.path) is None:
        return Skip(tree, "work is not finished: /wt:done has not recorded the current commit")
    live = sessions.live()
    current = next((entry for entry in git.worktrees(workspace.main) if entry.path == tree.path), tree)
    if live is None and current.lock is not None:
        return Skip(tree, "it is locked and the open sessions cannot be read")
    inside = sessions.inside(live, tree.path, current.lock)
    names = ", ".join(session.name for session in inside)
    if any(not session.idle for session in inside):
        return Skip(tree, f"a Claude session is working or waiting inside it ({names})")
    ahead = int(git.output(workspace.main, "rev-list", "--count", f"{workspace.branch}..{tree.branch}"))
    if ahead > 0:
        return MergeKeep(current) if inside else Merge(current)
    if inside:
        return Skip(tree, f"nothing left to merge but an idle session is open inside it ({names}), close it and run again")
    return Remove(current)


def merge(workspace, tree, tip) -> None:
    name = tree.branch[len(BRANCH_PREFIX):]
    print(f"=== merging {tree.branch} ===")
    messages = git.output(workspace.main, "log", "--format=* %s%n%n%b", "--reverse", f"{workspace.branch}..{tip}")
    message = f"merge: {name} worktree into {workspace.branch}\n\n{messages}"
    if not workspace.run_logged("merge", "--no-ff", tip, "-m", message):
        conflicts = git.output(workspace.main, "diff", "--name-only", "--diff-filter=U")
        if conflicts:
            raise MergeError(f"conflicts while merging {tree.branch}:\n{conflicts}\ngit output: {workspace.log}")
        raise MergeError(f"{tree.branch} could not be merged, git output: {workspace.log}")
    print(f"merged: {tree.branch}")
    regenerate(workspace, name)


def regenerate(workspace, name) -> None:
    """Rebuild and commit the files only the main checkout owns."""
    for command in workspace.config.after_merge:
        if not workspace.shell_logged(command):
            raise MergeError(f"the merge is committed, but this command failed: {command}\noutput: {workspace.log}")
    if not workspace.config.main_owned:
        return
    files = [f":(literal){path}" for path in git.changed_files(workspace.main, workspace.config.owned_pathspecs())]
    if not files:
        return
    message = f"chore: regenerate main-owned files after {name} merge"
    if not (workspace.run_logged("add", "-A", "--", *files) and workspace.run_logged("commit", "-m", message, "--", *files)):
        raise MergeError(f"the regenerated files could not be committed, git output: {workspace.log}")
    print("committed the regenerated files separately")


def remove(workspace, tree) -> None:
    """Call only right after classify said Remove. Never forces, and restores the lock when git refuses."""
    if tree.lock is not None:
        git.output(workspace.main, "worktree", "unlock", str(tree.path))
    if not workspace.run_logged("worktree", "remove", str(tree.path)):
        if tree.lock is not None:
            workspace.run_logged("worktree", "lock", "--reason", tree.lock, str(tree.path))
        print(f"left alone: {tree.branch}, git refused to remove {tree.path} (details: {workspace.log})")
        return
    if git.succeeds(workspace.main, "merge-base", "--is-ancestor", tree.branch, workspace.branch):
        workspace.run_logged("branch", "-D", tree.branch)
        print(f"removed: {tree.branch} (worktree folder and branch)")
    else:
        print(f"left alone: branch {tree.branch} has commits that are not in {workspace.branch}")


def plan(workspace, only=None) -> list:
    return [classify(workspace, tree) for tree in workspace.candidates(only)]


def show(workspace, only) -> None:
    actions = plan(workspace, only)
    for action in actions:
        print(action.describe())
    if not actions:
        print("no worktree-* branch with a linked worktree")
    if any(isinstance(action, Merge) for action in actions):
        for command in workspace.config.after_merge:
            print(f"after each merge runs: {command}")


def execute(workspace, only) -> None:
    if git.git_dir(Path.cwd()) != git.common_dir(Path.cwd()):
        raise MergeError("run this from the main checkout, not from a linked worktree")
    current = git.output(workspace.main, "rev-parse", "--abbrev-ref", "HEAD")
    if current != workspace.branch:
        raise MergeError(f"the main checkout is on {current}, not on {workspace.branch}")
    workspace.config.ensure_merge_driver(workspace.main)
    workspace.log.write_text("", encoding="utf-8")
    start = git.output(workspace.main, "rev-parse", "HEAD")
    if sessions.live() is None:
        print("warning: the open Claude sessions cannot be read, locked worktrees will be skipped")
    acted = False
    for tree in workspace.candidates(only):
        acted = classify(workspace, tree).apply(workspace) or acted
    if not acted:
        print("nothing to do: no worktree branch to merge or remove")
        return
    print("=== done ===")
    added = int(git.output(workspace.main, "rev-list", "--count", "--first-parent", f"{start}..HEAD"))
    if added:
        print(f"{added} commit(s) added to {workspace.branch}: git log --oneline --first-parent {start[:9]}..HEAD")
    print(f"git and hook output: {workspace.log}")


COMMANDS = {"list": show, "run": execute}


def main_command(arguments) -> int:
    if not arguments or arguments[0] not in COMMANDS or len(arguments) > 2:
        print("usage: wt merge list|run [branch]", file=sys.stderr)
        return 2
    only = arguments[1] if len(arguments) == 2 else None
    try:
        workspace = Workspace.open(Path.cwd())
        if only and not any(tree.branch == only for tree in workspace.candidates()):
            raise MergeError(f"{only} is not a worktree-* branch with a linked worktree")
        sys.stdout.reconfigure(line_buffering=True)
        COMMANDS[arguments[0]](workspace, only)
    except (MergeError, ConfigError, git.GitError) as error:
        print(f"STOP: {error}", file=sys.stderr)
        return 1
    return 0
