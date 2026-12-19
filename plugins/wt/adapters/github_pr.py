"""A branch whose commit is part of a pull request that GitHub merged into the default branch.

Looked up by commit, so a branch pushed under another name is found too. Prints the evidence and
exits 0, or exits 1. Needs the GitHub CLI, signed in.
"""
import json
import os
import subprocess
import sys

main = os.environ["WT_MAIN"]
default = os.environ["WT_DEFAULT"]
tip = os.environ["WT_TIP"]


def github(path, *options):
    result = subprocess.run(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/{path}", *options], cwd=main, capture_output=True, text=True,
    )
    if result.returncode == 0:
        return result.stdout
    if "HTTP 422" in result.stderr:
        # GitHub never saw this commit.
        sys.exit(1)
    print(result.stderr.strip(), file=sys.stderr)
    sys.exit(2)


def reached_default(commit) -> bool:
    """The merge must be in the local default branch, so nothing is deleted before a pull."""
    command = ["git", "-C", main, "merge-base", "--is-ancestor", commit, default]
    return subprocess.run(command, capture_output=True).returncode == 0


for request in json.loads(github(f"commits/{tip}/pulls")):
    merged = request.get("merge_commit_sha")
    if not (request.get("merged_at") and request["base"]["ref"] == default and merged and reached_default(merged)):
        continue
    # A commit that was force pushed away before the merge is still linked to the request.
    number = request["number"]
    if tip in github(f"pulls/{number}/commits?per_page=100", "--paginate", "--jq", ".[].sha").split():
        print(f"merged through pull request #{number}")
        sys.exit(0)
sys.exit(1)
