"""Git facts every command shares: which checkout is which, the default branch, the worktrees."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


class GitError(Exception):
    pass


def run(cwd, *args, env=None):
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
        env=env,
        stdin=subprocess.DEVNULL,
    )


def output(cwd, *args, env=None) -> str:
    result = run(cwd, *args, env=env)
    if result.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed in {cwd}: {result.stderr.strip()}")
    return result.stdout.rstrip("\n")


def succeeds(cwd, *args) -> bool:
    return run(cwd, *args).returncode == 0


def _rev_parse_path(path, *args):
    result = run(path, "rev-parse", *args)
    return Path(result.stdout.rstrip("\n")).resolve() if result.returncode == 0 else None


def common_dir(path):
    """The git directory shared by the main checkout and every linked worktree."""
    return _rev_parse_path(path, "--path-format=absolute", "--git-common-dir")


def git_dir(path):
    """The git directory of this checkout alone."""
    return _rev_parse_path(path, "--absolute-git-dir")


def is_linked_worktree(path) -> bool:
    return git_dir(path) != common_dir(path)


def main_checkout(path):
    common = common_dir(path)
    return common.parent if common is not None and common.name == ".git" else None


def default_branch(main) -> str:
    remote = run(main, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    candidates = [remote.stdout.strip().partition("/")[2]] if remote.returncode == 0 else []
    for name in [*candidates, "main", "master"]:
        if name and succeeds(main, "show-ref", "--verify", "--quiet", f"refs/heads/{name}"):
            return name
    return output(main, "rev-parse", "--abbrev-ref", "HEAD")


@dataclass(frozen=True)
class Worktree:
    path: Path
    branch: str | None
    lock: str | None


def worktrees(main) -> list:
    """Linked worktrees. The main checkout is not in the list."""
    entries = []
    for block in output(main, "worktree", "list", "--porcelain").split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if "worktree" not in fields:
            continue
        branch = fields.get("branch")
        entries.append(Worktree(
            path=Path(fields["worktree"]),
            branch=branch.replace("refs/heads/", "", 1) if branch else None,
            lock=fields.get("locked"),
        ))
    return entries[1:]


def changed_files(cwd, pathspecs=()) -> list:
    """Changed and untracked files of one checkout, relative to its root."""
    args = ["--no-optional-locks", "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all"]
    if pathspecs:
        args += ["--", *pathspecs]
    return [entry[3:] for entry in output(cwd, *args).split("\0") if entry]
