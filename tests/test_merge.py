import unittest

from support import RepositoryTest


class DoneTest(RepositoryTest):
    def test_refuses_uncommitted_changes_and_the_main_checkout(self):
        tree = self.create("login")
        self.write(tree / "half.txt", "x")

        self.assertEqual(self.wt("done", str(tree)).returncode, 1)
        self.assertEqual(self.wt("done", str(self.main)).returncode, 1)


class MergeTest(RepositoryTest):
    def run_merge(self, *args, **kwargs):
        return self.wt("merge", "run", *args, **kwargs)

    def test_merges_a_finished_branch_and_removes_its_worktree(self):
        tree = self.finished("login")

        result = self.run_merge()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.main / "feature.txt").is_file())
        self.assertFalse(tree.exists())
        self.assertNotIn("worktree-login", self.branches())
        self.assertIn("* add login", self.git("log", "-1", "--format=%B"))

    def test_leaves_a_branch_that_was_not_recorded(self):
        tree = self.create("login")
        self.write(tree / "feature.txt", "x")
        self.commit(tree, "add")

        result = self.run_merge()

        self.assertIn("not finished", result.stdout)
        self.assertTrue(tree.exists())

    def test_a_commit_after_done_needs_done_again(self):
        tree = self.finished("login")
        self.write(tree / "more.txt", "x")
        self.commit(tree, "more")

        self.assertIn("not finished", self.run_merge().stdout)
        self.assertTrue(tree.exists())

    def test_leaves_a_worktree_with_a_busy_session(self):
        tree = self.finished("login")
        self.set_sessions([{"cwd": str(tree), "status": "busy", "name": "worker"}])

        self.assertIn("working or waiting", self.run_merge().stdout)
        self.assertFalse((self.main / "feature.txt").exists())

    def test_finds_the_session_of_the_lock_wherever_it_works(self):
        self.finished("login")
        self.set_sessions([{"cwd": str(self.root), "status": "waiting", "sessionId": "login"}])

        self.assertIn("working or waiting", self.run_merge().stdout)

    def test_merges_but_keeps_a_worktree_with_an_idle_session(self):
        tree = self.finished("login")
        self.set_sessions([{"cwd": str(tree), "status": "idle", "name": "worker"}])

        result = self.run_merge()

        self.assertTrue((self.main / "feature.txt").is_file(), result.stdout)
        self.assertTrue(tree.exists())

    def test_leaves_locked_worktrees_when_sessions_cannot_be_read(self):
        tree = self.finished("login")
        self.sessions_file.write_text("not json")

        self.assertIn("cannot be read", self.run_merge().stdout)
        self.assertTrue(tree.exists())

    def test_removes_a_recorded_worktree_with_nothing_to_merge(self):
        tree = self.create("login")
        self.wt("done", str(tree))

        self.run_merge()

        self.assertFalse(tree.exists())

    def test_merges_one_named_branch_only(self):
        self.finished("login", file="login.txt")
        other = self.finished("search", file="search.txt")

        self.run_merge("worktree-login")

        self.assertTrue((self.main / "login.txt").is_file())
        self.assertFalse((self.main / "search.txt").exists())
        self.assertTrue(other.exists())

    def test_stops_on_a_conflict_and_leaves_it_to_the_user(self):
        self.finished("login", file="app.txt", content="theirs\n")
        self.write(self.main / "app.txt", "ours\n")
        self.commit(self.main, "ours")

        result = self.run_merge()

        self.assertEqual(result.returncode, 1)
        self.assertIn("app.txt", result.stderr)
        self.assertEqual(self.git("diff", "--name-only", "--diff-filter=U"), "app.txt")

    def test_refuses_to_run_from_a_worktree(self):
        tree = self.finished("login")

        self.assertEqual(self.run_merge(cwd=tree).returncode, 1)

    def test_list_changes_nothing(self):
        tree = self.finished("login")

        result = self.wt("merge", "list")

        self.assertIn("will merge: worktree-login", result.stdout)
        self.assertTrue(tree.exists())

    def test_rejects_unknown_settings(self):
        self.configure(mainOwnd=["x"])

        result = self.run_merge()

        self.assertEqual(result.returncode, 1)
        self.assertIn("mainOwnd", result.stderr)


class MainOwnedTest(RepositoryTest):
    def test_keeps_the_main_copy_regenerates_and_commits_it_separately(self):
        self.write(self.main / "generated/graph.txt", "base\n")
        self.write(self.main / ".gitattributes", "generated/** merge=main-owned -diff\n")
        self.configure(mainOwned=["generated/**"], afterMerge=["ls *.txt > generated/graph.txt"])
        self.finished("login", file="generated/graph.txt", content="from the worktree\n")
        self.write(self.main / "generated/graph.txt", "newer main\n")
        self.commit(self.main, "regenerate")

        result = self.wt("merge", "run")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.main / "generated/graph.txt").read_text(), "app.txt\n")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "chore: regenerate main-owned files after login merge")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_stops_when_the_after_merge_command_fails(self):
        self.configure(afterMerge=["exit 3"])
        tree = self.finished("login")

        result = self.wt("merge", "run")

        self.assertEqual(result.returncode, 1)
        self.assertIn("exit 3", result.stderr)
        self.assertTrue(tree.exists())


class MasterBranchTest(RepositoryTest):
    default_branch = "master"

    def test_merges_into_the_repository_default_branch(self):
        self.finished("login")

        result = self.wt("merge", "run")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.main / "feature.txt").is_file())


class StatusTest(RepositoryTest):
    def test_names_files_changed_in_more_than_one_place(self):
        self.finished("login", file="app.txt", content="a\n")
        self.finished("search", file="app.txt", content="b\n")

        result = self.wt("status")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("app.txt: wt-app-login, wt-app-search", result.stdout)
        self.assertIn("will merge: worktree-login", result.stdout)


if __name__ == "__main__":
    unittest.main()
