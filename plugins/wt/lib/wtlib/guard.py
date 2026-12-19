"""Main checkout guard, registered for PreToolUse, PostToolUse and PostToolUseFailure.

Edit, Write, NotebookEdit: denied on tracked or new files in the main checkout. Linked worktrees,
other repositories, non-git paths and ignored files pass.
Bash: the changed files of the main checkout are recorded before the command and compared after it.
A difference is reported to Claude, nothing is reverted. Not compared: ignored files, files the main
checkout owns (mainOwned), what a background command writes later, and what one command both writes
and commits.
A supervisor session, started with WT_SUPERVISOR=1, is not guarded.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

from . import git
from .config import Config, ConfigError

SUPERVISOR_ENV = "WT_SUPERVISOR"
SHOWN_FILES = 20


def load_config(main) -> Config:
    """A broken settings file must not switch the guard off."""
    try:
        return Config.load(main)
    except ConfigError:
        return Config()


def fingerprint(path):
    try:
        status = os.lstat(path)
    except OSError:
        return None
    return [status.st_mtime_ns, status.st_size]


def snapshot(main) -> dict:
    files = git.changed_files(main, load_config(main).other_pathspecs())
    return {name: fingerprint(main / name) for name in files}


def differences(main, before) -> list:
    """Files that are newly changed, or were written, removed or restored again."""
    changed = {name for name in snapshot(main) if name not in before}
    changed.update(name for name, seen in before.items() if fingerprint(main / name) != seen)
    return sorted(changed)


def state_file(tool_use_id) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", tool_use_id)
    return Path(tempfile.gettempdir()) / f"wt-guard-{os.getuid()}" / safe


def guard_command(payload, main, project) -> int:
    tool_use_id = payload.get("tool_use_id")
    if not tool_use_id:
        return 0
    state = state_file(tool_use_id)
    if payload.get("hook_event_name", "PreToolUse") == "PreToolUse":
        state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        state.write_text(json.dumps(snapshot(main)), encoding="utf-8")
        return 0
    if not state.is_file():
        return 0
    files = differences(main, json.loads(state.read_text(encoding="utf-8")))
    state.unlink()
    if not files:
        return 0
    listed = "\n".join(f"  {name}" for name in files[:SHOWN_FILES])
    if len(files) > SHOWN_FILES:
        listed += f"\n  and {len(files) - SHOWN_FILES} more"
    print(
        f"wt-guard: these files in the main checkout of {main.name} changed while this command ran:\n"
        f"{listed}\n"
        "Do not revert anything: the main checkout may hold uncommitted work of others, so never run "
        "git checkout, restore, reset, clean or stash there. If your command wrote these files, tell "
        "the user which ones and continue the work in a worktree (EnterWorktree). If it did not "
        "(another session or the user is editing), carry on.",
        file=sys.stderr,
    )
    return 2


def guard_edit(payload, main, project) -> int:
    tool_input = payload.get("tool_input") or {}
    target = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not target:
        return 0
    directory = Path(target).parent
    while not directory.is_dir() and directory != directory.parent:
        directory = directory.parent
    if git.common_dir(directory) != project or git.git_dir(directory) != project:
        return 0
    if git.succeeds(directory, "check-ignore", "-q", "--", target):
        return 0
    reason = (
        f"Blocked: {target} is in the main checkout of {main.name}. Call the EnterWorktree tool with a "
        "short task name, then repeat the edit inside the worktree. Only a supervisor session "
        f"({SUPERVISOR_ENV}=1) edits a main checkout."
    )
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    return 0


HANDLERS = {"Edit": guard_edit, "Write": guard_edit, "NotebookEdit": guard_edit, "Bash": guard_command}


def main_hook() -> int:
    if os.environ.get(SUPERVISOR_ENV):
        return 0
    payload = json.load(sys.stdin)
    handler = HANDLERS.get(payload.get("tool_name"))
    if handler is None:
        return 0
    project = git.common_dir(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".")
    if project is None or project.name != ".git":
        return 0
    return handler(payload, project.parent, project)
