"""Live Claude Code sessions, as `claude agents --json` reports them."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

LOCK_PREFIX = "claude-session:"


@dataclass(frozen=True)
class Session:
    name: str
    session_id: str
    cwd: str
    status: str

    @property
    def idle(self) -> bool:
        return self.status == "idle"


def live():
    """Every live session, or None when they cannot be read."""
    try:
        result = subprocess.run(
            ["claude", "agents", "--json"],
            capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
        )
        data = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not isinstance(data, list):
        return None
    return [
        Session(
            name=entry.get("name") or entry.get("sessionId") or "unnamed",
            session_id=entry.get("sessionId") or "",
            cwd=entry.get("cwd") or "",
            status=entry.get("status") or "unknown",
        )
        for entry in data
    ]


def inside(sessions, path, lock=None) -> list:
    """Sessions working in the directory, or named by the lock of its worktree."""
    root = Path(path).resolve()
    owner = lock[len(LOCK_PREFIX):] if lock and lock.startswith(LOCK_PREFIX) else None

    def is_inside(session):
        if owner and session.session_id == owner:
            return True
        if not session.cwd:
            return False
        cwd = Path(session.cwd).resolve()
        return cwd == root or root in cwd.parents

    return [session for session in sessions or [] if is_inside(session)]
