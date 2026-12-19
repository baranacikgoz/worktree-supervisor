import json
import shutil
import unittest

from support import RepositoryTest


class DeliveredTest(RepositoryTest):
    """Work that reached the default branch without its commits."""

    def branch_with(self, name, files, record=True):
        tree = self.create(name, session=name)
        for file, content in files.items():
            self.write_bytes(tree / file, content)
        self.commit(tree, f"add {name}")
        if record:
            self.assertEqual(self.wt("done", str(tree)).returncode, 0)
        return tree

    def write_bytes(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())

    def squash(self, name):
        self.git("merge", "--squash", "-q", f"worktree-{name}")
        self.git("commit", "-qm", f"squash {name}")

    def run_merge(self):
        result = self.wt("merge", "run")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def assert_removed(self, name):
        self.assertNotIn(f"worktree-{name}", self.branches())
        self.assertFalse((self.root / f"wt-app-{name}").exists())

    def assert_kept(self, name):
        self.assertIn(f"worktree-{name}", self.branches())

    def test_removes_a_squash_merged_branch_although_main_moved_on(self):
        tree = self.branch_with("login", {"feature.txt": "one\n"})
        self.write(tree / "second.txt", "two\n")
        self.commit(tree, "second")
        self.wt("done", str(tree))
        self.squash("login")
        self.write(self.main / "feature.txt", "rewritten later\n")
        self.commit(self.main, "later work")
        head = self.git("rev-parse", "HEAD")

        result = self.run_merge()

        self.assertIn("its changes are in main as commit", result.stdout)
        self.assert_removed("login")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def rebased(self, picks):
        tree = self.branch_with("login", {"one.txt": "one\n"}, record=False)
        self.write(tree / "two.txt", "two\n")
        self.commit(tree, "second")
        self.write(self.main / "other.txt", "main moved\n")
        self.commit(self.main, "other work")
        for commit in picks:
            self.git("cherry-pick", commit)

    def test_removes_a_rebase_merged_branch(self):
        self.rebased(["worktree-login~1", "worktree-login"])

        result = self.run_merge()

        self.assertIn("each of its commits is in main", result.stdout)
        self.assert_removed("login")

    def test_keeps_a_branch_that_was_only_partly_picked(self):
        self.rebased(["worktree-login"])

        self.run_merge()

        self.assert_kept("login")

    def test_needs_no_done_record_for_delivered_work(self):
        self.branch_with("login", {"feature.txt": "one\n"}, record=False)
        self.squash("login")

        self.run_merge()

        self.assert_removed("login")

    def test_still_leaves_a_new_worktree_without_commits_alone(self):
        self.create("login")

        self.assertIn("not finished", self.run_merge().stdout)
        self.assert_kept("login")

    def test_keeps_a_branch_that_got_work_after_the_squash(self):
        tree = self.branch_with("login", {"feature.txt": "one\n"}, record=False)
        self.squash("login")
        self.write(tree / "more.txt", "not delivered\n")
        self.commit(tree, "more")

        self.run_merge()

        self.assert_kept("login")

    def test_keeps_a_branch_whose_change_landed_on_another_identical_block(self):
        block = "a\nb\nc\nvalue = 1\nd\ne\nf\n"
        self.write(self.main / "list.txt", block * 2)
        self.commit(self.main, "two equal blocks")
        self.branch_with("login", {"list.txt": block.replace("1", "2") + block}, record=False)
        self.write(self.main / "list.txt", block + block.replace("1", "2"))
        self.commit(self.main, "the same edit, other block")

        self.run_merge()

        self.assert_kept("login")

    def test_looks_again_at_a_branch_that_got_a_commit_during_the_run(self):
        self.branch_with("first", {"first.txt": "one\n"})
        second = self.create("second", session="second")
        self.configure(afterMerge=[
            f'echo late > "{second}/late.txt" && git -C "{second}" add late.txt && git -C "{second}" commit -qm late'
        ])

        self.run_merge()

        self.assert_kept("second")
        self.assertTrue(second.exists())

    def test_keeps_a_branch_that_differs_only_in_whitespace(self):
        self.branch_with("login", {"a.py": "if x:\n    y()\nz()\n"}, record=False)
        self.write(self.main / "a.py", "if x:\n    y()\n    z()\n")
        self.commit(self.main, "almost the same")

        self.run_merge()

        self.assert_kept("login")

    def test_removes_a_squash_merged_binary_file(self):
        self.branch_with("login", {"logo.bin": b"\x00\x01branch"}, record=False)
        self.squash("login")

        self.run_merge()

        self.assert_removed("login")

    def test_keeps_a_branch_with_different_binary_content(self):
        self.branch_with("login", {"logo.bin": b"\x00\x01branch"}, record=False)
        self.write_bytes(self.main / "logo.bin", b"\x00\x01main")
        self.commit(self.main, "another logo")

        self.run_merge()

        self.assert_kept("login")

    def test_keeps_a_branch_with_a_file_mode_the_default_branch_lacks(self):
        tree = self.create("login")
        self.write(tree / "run.sh", "echo\n")
        (tree / "run.sh").chmod(0o755)
        self.commit(tree, "add an executable")
        self.write(self.main / "run.sh", "echo\n")
        self.commit(self.main, "add it, not executable")

        self.run_merge()

        self.assert_kept("login")

    def test_removes_delivered_work_whose_folder_is_gone(self):
        tree = self.branch_with("login", {"feature.txt": "one\n"}, record=False)
        self.squash("login")
        shutil.rmtree(tree)

        self.run_merge()

        self.assert_removed("login")
        self.assertNotIn("wt-app-login", self.git("worktree", "list"))

    def test_removes_a_branch_without_a_worktree_only_when_nothing_is_lost(self):
        self.git("branch", "worktree-empty")
        self.branch_with("work", {"feature.txt": "one\n"}, record=False)
        self.git("worktree", "unlock", str(self.root / "wt-app-work"))
        self.git("worktree", "remove", str(self.root / "wt-app-work"))

        result = self.run_merge()

        self.assertNotIn("worktree-empty", self.branches())
        self.assertIn("it has no worktree", result.stdout)
        self.assert_kept("work")

    def test_leaves_delivered_work_with_a_busy_session(self):
        tree = self.branch_with("login", {"feature.txt": "one\n"})
        self.squash("login")
        self.set_sessions([{"cwd": str(tree), "status": "busy"}])

        self.assertIn("working or waiting", self.run_merge().stdout)
        self.assert_kept("login")


class CheckCommandTest(RepositoryTest):
    """The mergedElsewhere commands of the settings."""

    def unmerged(self):
        tree = self.create("login")
        self.write(tree / "feature.txt", "one\n")
        self.commit(tree, "add")
        return tree

    def test_removes_a_branch_when_a_command_names_its_evidence(self):
        self.configure(mergedElsewhere=['test "$WT_BRANCH" = worktree-login && echo "shipped by hand" || exit 1'])
        tree = self.unmerged()

        result = self.wt("merge", "run")

        self.assertIn("shipped by hand", result.stdout)
        self.assertFalse(tree.exists(), result.stdout + result.stderr)

    def test_removes_nothing_on_a_silent_or_failing_command(self):
        self.configure(mergedElsewhere=["true", "exit 3"])
        tree = self.unmerged()

        result = self.wt("merge", "run")

        self.assertTrue(tree.exists())
        self.assertIn("check failed", result.stderr)

    def test_github_preset_wants_the_tip_in_a_pull_request_merged_into_main(self):
        answers = self.root / "answers"
        answers.mkdir()
        self.fake(self.root / "bin" / "gh", f"""case "$2" in
  */commits/*/pulls) f="{answers}/pulls" ;;
  *) f="{answers}/commits" ;;
esac
[ -f "$f" ] || {{ echo "gh: No commit found (HTTP 422)" >&2; exit 1; }}
cat "$f"
""")
        self.configure(mergedElsewhere=['python3 -I "$WT_PLUGIN/adapters/github_pr.py"'])
        tree = self.unmerged()
        tip = self.git("rev-parse", "HEAD", cwd=tree)
        head = self.git("rev-parse", "HEAD")
        request = {"number": 7, "merged_at": "x", "base": {"ref": "main"}, "merge_commit_sha": head}
        cases = {
            "commit unknown to GitHub": (None, tip),
            "not merged": ({**request, "merged_at": None}, tip),
            "merged into another branch": ({**request, "base": {"ref": "dev"}}, tip),
            "merge not pulled": ({**request, "merge_commit_sha": "f" * 40}, tip),
            "force pushed away": (request, "0" * 40),
        }
        for name, (pull, listed) in cases.items():
            (answers / "pulls").unlink(missing_ok=True)
            if pull:
                (answers / "pulls").write_text(json.dumps([pull]))
            (answers / "commits").write_text(listed + "\n")

            result = self.wt("merge", "run")

            self.assertTrue(tree.exists(), f"{name}: {result.stdout}{result.stderr}")
            self.assertNotIn("check failed", result.stderr, name)
        (answers / "pulls").write_text(json.dumps([request]))
        (answers / "commits").write_text(tip + "\n")

        result = self.wt("merge", "run")

        self.assertIn("pull request #7", result.stdout, result.stderr)
        self.assertFalse(tree.exists())


if __name__ == "__main__":
    unittest.main()
