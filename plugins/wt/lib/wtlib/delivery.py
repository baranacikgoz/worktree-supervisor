"""Is a branch's work in the default branch although its commits are not?

A squash or rebase merge leaves the branch ahead forever, and merging it again only brings
conflicts. Each check answers with one line of evidence, or None when it cannot tell. A branch is
deleted on that evidence, so a check errs toward None.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys

from . import git
from .config import PLUGIN_ROOT

CHECK_TIMEOUT_SECONDS = 60
NOT_DELIVERED = 1
COMMIT_LINE = re.compile(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def patch(main, *args, commits=None) -> bytes:
    """The patch text of two trees, or of the commits given, each below a line with its id."""
    result = subprocess.run(
        ["git", "-C", str(main), "diff-tree", "-p", "--no-renames", "--full-index", *args],
        input=commits, capture_output=True,
    )
    if result.returncode != 0:
        raise git.GitError(f"git diff-tree failed in {main}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def fingerprint(lines) -> bytes:
    """Equal for two patches that change the same lines in the same context, wherever in the file.

    Whitespace and binary content count. Not `git patch-id`: it drops whitespace unless Git is recent.
    """
    digest = hashlib.sha256()
    blobs = b""
    for line in lines:
        if line.startswith(b"index "):
            blobs = line
        elif line:
            if line.startswith(b"@@ "):
                line = b"@@"
            elif line.startswith(b"Binary files "):
                digest.update(blobs)
            digest.update(line + b"\n")
    return digest.digest()


def fingerprints(history) -> dict:
    """{commit: fingerprint} of the patches of several commits."""
    commits, lines = {}, []
    for line in history.split(b"\n"):
        if COMMIT_LINE.fullmatch(line):
            lines = commits.setdefault(line.decode(), [])
        else:
            lines.append(line)
    return {commit: fingerprint(lines) for commit, lines in commits.items()}


def changes(main, *revisions) -> dict:
    """{path: (new mode, status, old blob, new blob)} between two trees, or of one commit."""
    fields = git.output(main, "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", "--root", *revisions).split("\0")
    found = {}
    for index in range(0, len(fields) - 1, 2):
        _, mode, old, new, status = fields[index].split()
        found[fields[index + 1]] = (mode, status, old, new)
    return found


def same_change(branch, commit) -> bool:
    """The same files, modes and kinds of change. From the same content they reach the same content."""
    return branch.keys() == commit.keys() and all(
        commit[path][:2] == branch[path][:2]
        and (commit[path][2] != branch[path][2] or commit[path][3] == branch[path][3])
        for path in branch
    )


def fork_point(main, default, tip):
    fork = git.run(main, "merge-base", default, tip)
    return fork.stdout.strip() if fork.returncode == 0 else None


def twin(main, fork, default, before, after):
    """The commit of the default branch that makes exactly the change from before to after."""
    files = changes(main, before, after)
    if not files:
        return None
    paths = [f":(literal){path}" for path in files]
    candidates = git.output(main, "rev-list", "--no-merges", f"{fork}..{default}", "--", *paths)
    if not candidates:
        return None
    wanted = fingerprint(patch(main, before, after).split(b"\n"))
    history = patch(main, "--stdin", "--root", commits=f"{candidates}\n".encode())
    for commit, found in fingerprints(history).items():
        if found == wanted and same_change(files, changes(main, commit)):
            return commit
    return None


class SquashedCommit:
    """One commit of the default branch makes exactly the change the whole branch makes."""

    def evidence(self, main, default, branch, tip):
        fork = fork_point(main, default, tip)
        commit = fork and twin(main, fork, default, fork, tip)
        return f"its changes are in {default} as commit {commit[:9]}" if commit else None


class RebasedCommits:
    """Every commit of the branch has its own twin in the default branch."""

    def evidence(self, main, default, branch, tip):
        fork = fork_point(main, default, tip)
        # A rebase drops merge commits, and with them whatever their conflicts were resolved to.
        if not fork or git.output(main, "rev-list", "--merges", f"{fork}..{tip}"):
            return None
        own = git.output(main, "rev-list", f"{fork}..{tip}").split()
        twins = set()
        for commit in own:
            found = twin(main, fork, default, f"{commit}^", commit)
            if found is None or found in twins:
                return None
            twins.add(found)
        return f"each of its commits is in {default}" if twins else None


class CommandCheck:
    """A command of the repository's settings: exit 0 with a line of evidence, or exit 1."""

    def __init__(self, command, config):
        self.command = command
        self.config = config

    def evidence(self, main, default, branch, tip):
        env = self.config.environment(
            WT_MAIN=str(main), WT_DEFAULT=default, WT_BRANCH=branch, WT_TIP=tip, WT_PLUGIN=str(PLUGIN_ROOT),
        )
        try:
            result = subprocess.run(
                self.command, shell=True, cwd=main, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=CHECK_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            print(f"warning: check timed out for {branch}: {self.command}", file=sys.stderr)
            return None
        lines = result.stdout.strip().splitlines()
        if result.returncode == 0 and lines:
            return lines[0]
        if result.returncode not in (0, NOT_DELIVERED):
            detail = result.stderr.strip().splitlines()[-1:] or [f"exit {result.returncode}"]
            print(f"warning: check failed for {branch}: {detail[0]}", file=sys.stderr)
        return None


def checks(config) -> tuple:
    return (SquashedCommit(), RebasedCommits(), *(CommandCheck(command, config) for command in config.merged_elsewhere))
