"""WorktreeCreate hook: a locked worktree next to the main checkout, with the ignored files it needs.

Reads {"name", "cwd", "session_id"} on stdin and prints only the worktree path on stdout.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import git, sessions
from .config import Config, ConfigError

INCLUDE_FILE = ".worktreeinclude"
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
FETCH_TIMEOUT_SECONDS = 15


def log(message) -> None:
    print(f"wt: {message}", file=sys.stderr)


class CreateError(Exception):
    pass


def start_point(main, default) -> str:
    """The local default branch, or origin's when the local one has no commits of its own."""
    if not git.succeeds(main, "rev-parse", "--verify", "--quiet", default):
        return "HEAD"
    if not git.succeeds(main, "remote", "get-url", "origin"):
        return default
    try:
        subprocess.run(
            ["git", "-C", str(main), "fetch", "--quiet", "origin", default],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=FETCH_TIMEOUT_SECONDS, check=True,
        )
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        log("fetch failed, using local refs")
    remote = f"origin/{default}"
    if not git.succeeds(main, "rev-parse", "--verify", "--quiet", remote):
        return default
    if git.succeeds(main, "merge-base", "--is-ancestor", default, remote):
        return remote
    if not git.succeeds(main, "merge-base", "--is-ancestor", remote, default):
        log(f"local {default} and {remote} have diverged, starting from local {default}")
    return default


def free_branch(main, name) -> str:
    branch, number = f"worktree-{name}", 2
    while git.succeeds(main, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"):
        branch, number = f"worktree-{name}-{number}", number + 1
    return branch


def included_entries(main) -> list:
    """Ignored files and directories that .worktreeinclude matches, outermost first."""
    include = Path(main) / INCLUDE_FILE
    if not include.is_file():
        return []
    listed = git.output(
        main, "ls-files", "-z", "--others", "--ignored", f"--exclude-from={include}", "--directory",
    )
    candidates = [entry for entry in listed.split("\0") if entry]
    if not candidates:
        return []
    check = subprocess.run(
        ["git", "-C", str(main), "check-ignore", "-z", "--stdin"],
        input="\0".join(candidates) + "\0",
        capture_output=True, encoding="utf-8", errors="surrogateescape",
    )
    ignored = sorted(entry for entry in check.stdout.split("\0") if entry)
    chosen = []
    for entry in ignored:
        if not any(entry.startswith(parent) for parent in chosen if parent.endswith("/")):
            chosen.append(entry)
    return chosen


def clone_command(source, target) -> list:
    """Copy on write where the file system can, so a large dependency folder costs almost nothing."""
    flags = ["-Rc"] if sys.platform == "darwin" else ["-R", "--reflink=auto"]
    return ["cp", *flags, str(source), str(target)]


def copy_entry(main, target_root, entry) -> None:
    relative = entry.rstrip("/")
    source, target = Path(main) / relative, Path(target_root) / relative
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if subprocess.run(clone_command(source, target), capture_output=True).returncode == 0:
        log(f"copied {relative}")
        return
    if source.is_dir():
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target)
    log(f"copied {relative}")


def run_after_create(config, main, directory) -> None:
    env = config.environment(WT_MAIN=str(main), WT_DIR=str(directory), WT_PLUGIN=str(PLUGIN_ROOT))
    for command in config.after_create:
        log(f"running: {command}")
        result = subprocess.run(
            command, shell=True, cwd=directory, env=env, stdin=subprocess.DEVNULL, stdout=sys.stderr,
        )
        if result.returncode != 0:
            log(f"command failed, run it in {directory}: {command}")


def create(payload) -> Path:
    name, cwd = payload.get("name"), payload.get("cwd")
    if not name or not cwd:
        raise CreateError("hook input needs name and cwd")
    main = git.main_checkout(cwd)
    if main is None:
        raise CreateError(f"not a git repository with a main checkout: {cwd}")
    config = Config.load(main)
    slug = name.replace("/", "-")
    directory = main.parent / f"wt-{main.name}-{slug}"

    if any(tree.path.resolve() == directory.resolve() for tree in git.worktrees(main)):
        return directory
    if directory.exists():
        raise CreateError(f"{directory} exists but is not a worktree of {main}")

    config.ensure_merge_driver(main)
    branch = free_branch(main, name)
    base = start_point(main, git.default_branch(main))
    # Locked from the moment it exists: a merge run may look while files are still being copied.
    owner = sessions.LOCK_PREFIX + (payload.get("session_id") or "unknown")
    git.output(
        main, "worktree", "add", "--quiet", "--lock", "--reason", owner, "-b", branch, str(directory), base,
        env=config.environment(),
    )
    log(f"created {directory} on {branch} from {base}")

    for entry in included_entries(main):
        copy_entry(main, directory, entry)
    run_after_create(config, main, directory)
    return directory


def main_hook() -> int:
    try:
        print(create(json.load(sys.stdin)))
    except (CreateError, ConfigError, git.GitError, OSError, ValueError) as error:
        log(error)
        return 1
    return 0
