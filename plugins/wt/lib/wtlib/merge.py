"""Merge every finished worktree-* branch into the default branch, one at a time.

A branch is merged only when its tree is clean, its current commit is recorded as finished
(done.py) and no Claude Code session is busy or waiting inside it. A branch whose work is in the
default branch already (delivery.py) is removed instead, and needs no record. Each branch is checked
right before the action on it, never from an earlier snapshot. A removal is never forced, so git
refuses a tree that holds changed or new files.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import delivery, done, git, sessions
from .config import Config, ConfigError

BRANCH_PREFIX = "worktree-"
LOG_FILE = "wt-merge.log"
NOTHING_LEFT = "nothing left to merge"


class MergeError(Exception):
    pass


@dataclass(frozen=True)
class Candidate:
    """A worktree-* branch, with its linked worktree when it has one."""

    branch: str
    tip: str
    tree: git.Worktree | None


@dataclass(frozen=True)
class Workspace:
    main: Path
    branch: str
    config: Config
    checks: tuple

    @classmethod
    def open(cls, cwd) -> "Workspace":
        main = git.main_checkout(cwd)
        if main is None:
            raise MergeError("this is not a git repository")
        config = Config.load(main)
        return cls(main=main, branch=git.default_branch(main), config=config, checks=delivery.checks(config))

    @property
    def log(self) -> Path:
        return git.common_dir(self.main) / LOG_FILE

    def candidates(self, only=None) -> list:
        trees = {tree.branch: tree for tree in git.worktrees(self.main) if tree.branch}
        refs = git.output(self.main, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/")
        found = []
        for line in refs.splitlines():
            ref, tip = line.split(" ")
            branch = ref[len("refs/heads/"):]
            if branch.startswith(BRANCH_PREFIX) and only in (None, branch):
                found.append(Candidate(branch, tip, trees.get(branch)))
        return found

    def delivered(self, candidate):
        for check in self.checks:
            evidence = check.evidence(self.main, self.branch, candidate.branch, candidate.tip)
            if evidence:
                return evidence
        return None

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
    """What a run does with one branch. Each subclass is one answer."""

    candidate: Candidate

    @property
    def branch(self) -> str:
        return self.candidate.branch

    def describe(self) -> str:
        raise NotImplementedError

    def apply(self, workspace) -> bool:
        """Carry the action out. Returns whether anything changed."""
        raise NotImplementedError


@dataclass(frozen=True)
class Skip(Action):
    reason: str

    def describe(self) -> str:
        return f"skipped: {self.branch}, {self.reason}"

    def apply(self, workspace) -> bool:
        print(self.describe())
        return False


class Merge(Action):
    def describe(self) -> str:
        return f"will merge: {self.branch}"

    def apply(self, workspace) -> bool:
        tip = done.recorded(self.candidate.tree.path)
        if tip is None:
            # The recorded commit is merged, not the branch name: a newer commit has no record.
            print(f"left alone: {self.branch} changed, run again")
            return False
        merge(workspace, self.branch, tip)
        self.follow_up(workspace)
        return True

    def follow_up(self, workspace) -> None:
        # The merge and the commands after it take time: look again before touching the worktree.
        for candidate in workspace.candidates(self.branch):
            after = classify(workspace, candidate)
            if isinstance(after, Merge):
                print(f"left alone: {self.branch} got new commits during the merge, run again")
            else:
                after.apply(workspace)


class MergeKeep(Merge):
    def describe(self) -> str:
        return f"will merge and keep the worktree (idle session inside): {self.branch}"


@dataclass(frozen=True)
class Remove(Action):
    evidence: str

    def describe(self) -> str:
        return f"will remove: {self.branch} ({self.evidence})"

    def apply(self, workspace) -> bool:
        print(f"=== removing {self.branch} ({self.evidence}) ===")
        return remove(workspace, self.candidate)


def classify(workspace, candidate) -> Action:
    tree = candidate.tree
    present = tree is not None and tree.path.is_dir()
    if present and git.changed_files(tree.path):
        return Skip(candidate, "the worktree has uncommitted changes")
    ahead = int(git.output(workspace.main, "rev-list", "--count", f"{workspace.branch}..{candidate.tip}"))
    evidence = workspace.delivered(candidate) if ahead else None
    if tree is None:
        if ahead and not evidence:
            return Skip(candidate, f"it has no worktree and its commits are not in {workspace.branch}")
        return Remove(candidate, evidence or NOTHING_LEFT)

    if not evidence and not (present and done.recorded(tree.path)):
        if not present:
            return Skip(candidate, f"its folder is missing: {tree.path}")
        return Skip(candidate, "work is not finished: /wt:done has not recorded the current commit")
    live = sessions.live()
    current = next((entry for entry in git.worktrees(workspace.main) if entry.path == tree.path), tree)
    if live is None and current.lock is not None:
        return Skip(candidate, "it is locked and the open sessions cannot be read")
    inside = sessions.inside(live, tree.path, current.lock)
    names = ", ".join(session.name for session in inside)
    if any(not session.idle for session in inside):
        return Skip(candidate, f"a Claude session is working or waiting inside it ({names})")
    candidate = Candidate(candidate.branch, candidate.tip, current)
    if ahead and not evidence:
        return MergeKeep(candidate) if inside else Merge(candidate)
    if inside:
        done_with = evidence or NOTHING_LEFT
        return Skip(candidate, f"{done_with}, but an idle session is open inside it ({names}), close it and run again")
    return Remove(candidate, evidence or NOTHING_LEFT)


def merge(workspace, branch, tip) -> None:
    name = branch[len(BRANCH_PREFIX):]
    print(f"=== merging {branch} ===")
    messages = git.output(workspace.main, "log", "--format=* %s%n%n%b", "--reverse", f"{workspace.branch}..{tip}")
    message = f"merge: {name} worktree into {workspace.branch}\n\n{messages}"
    if not workspace.run_logged("merge", "--no-ff", tip, "-m", message):
        conflicts = git.output(workspace.main, "diff", "--name-only", "--diff-filter=U")
        if conflicts:
            raise MergeError(f"conflicts while merging {branch}:\n{conflicts}\ngit output: {workspace.log}")
        raise MergeError(f"{branch} could not be merged, git output: {workspace.log}")
    print(f"merged: {branch}")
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


def remove(workspace, candidate) -> bool:
    """Call only right after classify said Remove. Never forces, and restores the lock when git refuses."""
    tree, branch = candidate.tree, candidate.branch
    if tree is not None:
        if tree.lock is not None:
            git.output(workspace.main, "worktree", "unlock", str(tree.path))
        if not workspace.run_logged("worktree", "remove", str(tree.path)):
            if tree.lock is not None:
                workspace.run_logged("worktree", "lock", "--reason", tree.lock, str(tree.path))
            print(f"left alone: {branch}, git refused to remove {tree.path} (details: {workspace.log})")
            return False
    # Only the commit that was checked may go.
    if git.output(workspace.main, "rev-parse", f"refs/heads/{branch}") != candidate.tip:
        print(f"left alone: branch {branch} got new commits, run again")
        return False
    if not workspace.run_logged("branch", "-D", branch):
        print(f"left alone: branch {branch} could not be deleted (details: {workspace.log})")
        return False
    what = "worktree folder and branch" if tree else "branch"
    print(f"removed: {branch} ({what}, was at {candidate.tip[:9]})")
    return True


def plan(workspace, only=None) -> list:
    return [classify(workspace, candidate) for candidate in workspace.candidates(only)]


def show(workspace, only) -> None:
    actions = plan(workspace, only)
    for action in actions:
        print(action.describe())
    if not actions:
        print("no worktree-* branch")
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
    for branch in [candidate.branch for candidate in workspace.candidates(only)]:
        # Looked up again: the merges before it take time, and a session may have committed.
        for candidate in workspace.candidates(branch):
            acted = classify(workspace, candidate).apply(workspace) or acted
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
        if only and not workspace.candidates(only):
            raise MergeError(f"{only} is not a worktree-* branch")
        sys.stdout.reconfigure(line_buffering=True)
        COMMANDS[arguments[0]](workspace, only)
    except (MergeError, ConfigError, git.GitError, subprocess.CalledProcessError) as error:
        print(f"STOP: {error}", file=sys.stderr)
        return 1
    return 0
