"""SessionStart hook: its plain output becomes context, so every session knows the worktree rules."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import git
from .guard import SUPERVISOR_ENV

RULES = Path(__file__).resolve().parents[2] / "rules"


def main_hook() -> int:
    payload = json.load(sys.stdin)
    if git.common_dir(payload.get("cwd") or ".") is None:
        return 0
    role = "supervisor" if os.environ.get(SUPERVISOR_ENV) else "worker"
    for name in ("common", role):
        print((RULES / f"{name}.md").read_text(encoding="utf-8"))
    return 0
