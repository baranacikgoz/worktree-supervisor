"""A throwaway repository, a fake `claude` command and a way to call wt.py as the hooks do."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "wt"
SCRIPT = PLUGIN / "scripts" / "wt.py"


class RepositoryTest(unittest.TestCase):
    default_branch = "main"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.main = self.root / "app"
        self.main.mkdir()
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        self.sessions_file = self.root / "sessions.json"
        self.set_sessions([])
        self.fake(bin_dir / "claude", 'cat "$FAKE_SESSIONS"\n')
        self.fake(bin_dir / "npm", 'echo "$PWD $*" >>"$FAKE_NPM_LOG"\n')
        (self.root / "tmp").mkdir()
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "WT_", "CLAUDE"))},
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "FAKE_SESSIONS": str(self.sessions_file),
            "FAKE_NPM_LOG": str(self.root / "npm.log"),
            "TMPDIR": str(self.root / "tmp"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
        self.git("init", "-q", "-b", self.default_branch)
        self.write(self.main / "app.txt", "one\n")
        self.commit(self.main, "init")

    def fake(self, path, body):
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(0o755)

    def set_sessions(self, sessions):
        self.sessions_file.write_text(json.dumps(sessions), encoding="utf-8")

    def git(self, *args, cwd=None):
        result = subprocess.run(
            ["git", "-C", str(cwd or self.main), *args], env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, f"git {args}: {result.stderr}")
        return result.stdout.strip()

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def commit(self, checkout, message):
        self.git("add", "-A", cwd=checkout)
        self.git("commit", "-qm", message, cwd=checkout)

    def configure(self, **settings):
        self.write(self.main / ".claude" / "wt.json", json.dumps(settings))
        self.commit(self.main, "configure wt")

    def wt(self, *args, cwd=None, payload=None, **env):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            cwd=cwd or self.main,
            env={**self.env, **env},
            input=json.dumps(payload) if payload is not None else "",
            capture_output=True,
            text=True,
        )

    def create(self, name, session="s1"):
        result = self.wt("create", payload={"name": name, "cwd": str(self.main), "session_id": session})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1, "the hook prints only the path")
        return Path(result.stdout.strip())

    def finished(self, name, file="feature.txt", content="work\n"):
        tree = self.create(name, session=name)
        self.write(tree / file, content)
        self.commit(tree, f"add {name}")
        result = self.wt("done", str(tree))
        self.assertEqual(result.returncode, 0, result.stderr)
        return tree

    def branches(self):
        return self.git("branch", "--format=%(refname:short)").splitlines()
