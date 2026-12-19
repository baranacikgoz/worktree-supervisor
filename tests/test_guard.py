import json
import unittest

from support import RepositoryTest


class GuardTest(RepositoryTest):
    def edit(self, path, **env):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Edit", "tool_input": {"file_path": str(path)}}
        result = self.wt("guard", payload=payload, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] if result.stdout else "pass"

    def bash(self, change, project=None):
        payload = {"tool_name": "Bash", "tool_use_id": "toolu_1", "tool_input": {"command": "x"}}
        env = {"CLAUDE_PROJECT_DIR": str(project or self.main)}
        self.wt("guard", payload={**payload, "hook_event_name": "PreToolUse"}, **env)
        change()
        return self.wt("guard", payload={**payload, "hook_event_name": "PostToolUse"}, **env)

    def test_denies_tracked_and_new_files_of_the_main_checkout(self):
        self.assertEqual(self.edit(self.main / "app.txt"), "deny")
        self.assertEqual(self.edit(self.main / "new/dir/file.txt"), "deny")

    def test_passes_ignored_files_worktrees_and_other_places(self):
        self.write(self.main / ".gitignore", "*.local\n")
        tree = self.create("login")

        self.assertEqual(self.edit(self.main / "a.local"), "pass")
        self.assertEqual(self.edit(tree / "app.txt"), "pass")
        self.assertEqual(self.edit(self.root / "elsewhere.txt"), "pass")

    def test_passes_a_supervisor_session(self):
        self.assertEqual(self.edit(self.main / "app.txt", WT_SUPERVISOR="1"), "pass")

    def test_reports_what_a_command_changed_in_the_main_checkout(self):
        result = self.bash(lambda: self.write(self.main / "app.txt", "changed by a command\n"))

        self.assertEqual(result.returncode, 2)
        self.assertIn("app.txt", result.stderr)

    def test_reports_a_dirty_file_that_a_command_restored(self):
        self.write(self.main / "app.txt", "uncommitted work of somebody\n")

        result = self.bash(lambda: self.git("checkout", "--", "app.txt"))

        self.assertEqual(result.returncode, 2)

    def test_stays_quiet_when_nothing_changed(self):
        self.write(self.main / "app.txt", "already dirty\n")

        self.assertEqual(self.bash(lambda: None).returncode, 0)

    def test_guards_the_main_checkout_from_a_session_started_in_a_worktree(self):
        tree = self.create("login")

        result = self.bash(lambda: self.write(self.main / "leak.txt", "x"), project=tree)

        self.assertEqual(result.returncode, 2)

    def test_ignores_files_the_main_checkout_owns(self):
        self.configure(mainOwned=["**/generated/**"])

        result = self.bash(lambda: self.write(self.main / "generated/graph.json", "{}"))

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_stays_on_when_the_settings_file_is_broken(self):
        self.write(self.main / ".claude/wt.json", "{ broken")

        self.assertEqual(self.edit(self.main / "app.txt"), "deny")


class SessionStartTest(RepositoryTest):
    def rules(self, cwd, **env):
        return self.wt("session-start", payload={"cwd": str(cwd)}, **env).stdout

    def test_tells_a_session_its_role(self):
        self.assertIn("is a worker", self.rules(self.main))
        self.assertIn("is the supervisor", self.rules(self.main, WT_SUPERVISOR="1"))

    def test_says_nothing_outside_git(self):
        self.assertEqual(self.rules(self.root / "bin"), "")


if __name__ == "__main__":
    unittest.main()
