"""Reinstall the npm packages of a new worktree where its lock file differs from the main checkout's."""
import os
import subprocess
from pathlib import Path

main = Path(os.environ["WT_MAIN"])
directory = Path(os.environ["WT_DIR"])

listed = subprocess.run(
    ["git", "-C", str(directory), "ls-files", "-z", "--", "package-lock.json", "*/package-lock.json"],
    capture_output=True, text=True, check=True,
).stdout

failed = False
for name in filter(None, listed.split("\0")):
    folder = (directory / name).parent
    source = main / name
    if not (source.parent / "node_modules").is_dir():
        # The main checkout never installed this package, so a worktree does not need it either.
        continue
    installed = (folder / "node_modules").is_dir()
    if installed and source.is_file() and source.read_bytes() == (directory / name).read_bytes():
        continue
    print(f"wt: running npm ci in {folder}", flush=True)
    result = subprocess.run(["npm", "ci", "--no-audit", "--no-fund", "--prefer-offline"], cwd=folder)
    failed = failed or result.returncode != 0

raise SystemExit(1 if failed else 0)
