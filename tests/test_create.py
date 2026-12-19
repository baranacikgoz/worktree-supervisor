import unittest

from support import RepositoryTest


class CreateTest(RepositoryTest):
    def test_creates_a_locked_sibling_worktree_on_its_own_branch(self):
        tree = self.create("login")

        self.assertEqual(tree, self.root / "wt-app-login")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD", cwd=tree), "worktree-login")
        self.assertIn("locked claude-session:s1", self.git("worktree", "list", "--porcelain"))

    def test_returns_the_existing_worktree_for_the_same_name(self):
        self.assertEqual(self.create("login"), self.create("login"))

    def test_picks_a_free_branch_name(self):
        self.git("branch", "worktree-login")

        tree = self.create("login")

        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD", cwd=tree), "worktree-login-2")

    def test_copies_only_ignored_files_that_worktreeinclude_matches(self):
        self.write(self.main / ".gitignore", "*.env\nnode_modules/\nconfig/\nbuild/\n")
        self.write(self.main / ".worktreeinclude", "*.env\nnode_modules/\nconfig/secrets.json\n")
        self.commit(self.main, "ignore rules")
        for name in (
            ".env", "secrets/a.env", "secrets/deep/b.env", "web/node_modules/pkg/index.js",
            "config/secrets.json", "config/other.json", "build/out.bin",
        ):
            self.write(self.main / name, name)
        self.write(self.main / "notes.txt", "untracked, not ignored")

        tree = self.create("login")

        for name in (".env", "secrets/a.env", "secrets/deep/b.env", "web/node_modules/pkg/index.js", "config/secrets.json"):
            self.assertEqual((tree / name).read_text(), name, name)
        for name in ("config/other.json", "build/out.bin", "notes.txt"):
            self.assertFalse((tree / name).exists(), name)

    def test_runs_after_create_commands_in_the_new_worktree(self):
        self.configure(afterCreate=['echo "$WT_MAIN" > where.txt'])

        tree = self.create("login")

        self.assertEqual((tree / "where.txt").read_text().strip(), str(self.main))

    def test_node_preset_reinstalls_only_where_the_lock_file_differs(self):
        self.write(self.main / ".gitignore", "node_modules/\n")
        self.write(self.main / ".worktreeinclude", "node_modules/\n")
        self.write(self.main / "same/package-lock.json", "{}")
        self.write(self.main / "changed/package-lock.json", "{}")
        self.write(self.main / "never-installed/package-lock.json", "{}")
        self.configure(afterCreate=['python3 -I "$WT_PLUGIN/adapters/node_deps.py"'])
        self.write(self.main / "same/node_modules/a.js", "")
        self.write(self.main / "changed/node_modules/a.js", "")
        self.write(self.main / "changed/package-lock.json", '{"edited": true}')

        tree = self.create("login")

        calls = (self.root / "npm.log").read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith(f"{tree / 'changed'} ci"), calls[0])

    def test_refuses_a_directory_that_is_not_its_worktree(self):
        (self.root / "wt-app-login").mkdir()

        result = self.wt("create", payload={"name": "login", "cwd": str(self.main)})

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
