"""Modes, escalation, the log, the real hook entry point, and failing open."""
import json
import os
import subprocess
import sys
import time
import unittest

from helpers import REPO, GuardTest, human, said, used

from onceburned import core
from onceburned.rules import ALL_RULES

RUN = os.path.join(REPO, "hooks", "run.py")
UNPROVEN = [human("go"), used("Edit", {"file_path": "/repo/a.py"}), said("All tests pass.")]


class Modes(GuardTest):
    def test_off_switches_a_rule_off_and_leaves_the_others_on(self):
        self.set_modes({"git-blanket": "off"})
        self.assertAllowed(self.bash("git add -A"))
        self.assertBlocked(self.bash("cat .env"), "secret-print")

    def test_warn_lets_the_call_through_and_tells_both_the_person_and_the_model(self):
        self.set_modes({"git-blanket": "warn"})
        answer = self.bash("git add -A")
        self.assertWarned(answer, "git-blanket")
        self.assertIn("git-blanket", answer["hookSpecificOutput"]["additionalContext"])

    def test_a_mistyped_mode_or_rule_does_not_switch_anything_off(self):
        self.set_modes({"git-blanket": "of", "git-blankett": "off"})
        self.assertBlocked(self.bash("git add -A"), "git-blanket")

    def test_a_broken_config_file_falls_back_to_defaults(self):
        with open(os.environ["ONCEBURNED_CONFIG"], "w") as handle:
            handle.write("{not json")
        self.assertBlocked(self.bash("git add -A"), "git-blanket")

    def test_every_rule_has_what_the_engine_needs(self):
        ids = [rule.ID for rule in ALL_RULES]
        self.assertEqual(len(ids), len(set(ids)))
        for rule in ALL_RULES:
            self.assertIn(rule.EVENT, ("PreToolUse", "Stop"), rule.ID)
            self.assertIn(rule.DEFAULT_MODE, core.MODES, rule.ID)
            self.assertTrue(rule.__doc__ and "The burn:" in rule.__doc__,
                            "{} must say what it cost once".format(rule.ID))


class Escalation(GuardTest):
    def test_a_warning_shown_three_times_becomes_a_block(self):
        self.set_modes({"unproven-done": "escalate"})
        self.assertWarned(self.stop(UNPROVEN), "unproven-done")
        self.assertWarned(self.stop(UNPROVEN), "unproven-done")
        text = self.assertBlocked(self.stop(UNPROVEN), "unproven-done")
        self.assertIn("started as a warning", text)

    def test_after_a_block_it_warns_again_for_an_hour(self):
        self.set_modes({"unproven-done": "escalate"})
        for _ in range(2):
            self.stop(UNPROVEN)
        self.assertBlocked(self.stop(UNPROVEN), "unproven-done")
        self.assertWarned(self.stop(UNPROVEN), "unproven-done")
        later = time.time() + core.ESCALATE_EVERY + 1
        self.assertTrue(core.should_escalate("s1", "unproven-done", now=later))

    def test_each_session_counts_on_its_own(self):
        self.set_modes({"unproven-done": "escalate"})
        for _ in range(2):
            self.stop(UNPROVEN, session_id="a")
        self.assertWarned(self.stop(UNPROVEN, session_id="b"), "unproven-done")
        self.assertBlocked(self.stop(UNPROVEN, session_id="a"), "unproven-done")


class LogAndState(GuardTest):
    def test_every_finding_is_one_log_line(self):
        self.bash("git add -A")
        self.stop(UNPROVEN)
        with open(os.path.join(os.environ["ONCEBURNED_HOME"], "log.jsonl")) as handle:
            lines = [json.loads(line) for line in handle]
        self.assertEqual([(l["rule"], l["action"]) for l in lines],
                         [("git-blanket", "block"), ("unproven-done", "warn")])

    def test_old_state_files_are_swept_and_fresh_ones_kept(self):
        core.should_escalate("old", "unproven-done")
        core.should_escalate("new", "unproven-done")
        folder = os.path.join(os.environ["ONCEBURNED_HOME"], "state")
        old = os.path.join(folder, "old.unproven-done.json")
        stale = time.time() - core.STATE_KEEP_SECONDS - 60
        os.utime(old, (stale, stale))
        core.sweep_state()
        self.assertEqual(os.listdir(folder), ["new.unproven-done.json"])


class RealEntryPoint(GuardTest):
    """The file Claude Code actually runs, fed the way Claude Code feeds it."""

    def hook(self, stdin_text):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, RUN], input=stdin_text, env=env,
                              capture_output=True, text=True, timeout=30)

    def test_blocks_through_the_real_script(self):
        done = self.hook(json.dumps({
            "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.tmp,
            "session_id": "s1", "tool_input": {"command": "git push --force"}}))
        self.assertEqual(done.returncode, 0)
        answer = json.loads(done.stdout)
        self.assertEqual(answer["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_says_nothing_for_an_ordinary_command(self):
        done = self.hook(json.dumps({
            "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.tmp,
            "session_id": "s1", "tool_input": {"command": "ls -la"}}))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_fails_open_on_input_it_cannot_read(self):
        for stdin_text in ("", "not json", "[]", json.dumps({"hook_event_name": "Stop",
                                                             "transcript_path": "/nonexistent"})):
            with self.subTest(stdin=stdin_text):
                done = self.hook(stdin_text)
                self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_leaves_no_bytecode_in_the_plugin_folder(self):
        before = self.pycache_count()
        subprocess.run([sys.executable, RUN], input="{}", capture_output=True, text=True, timeout=30)
        self.assertEqual(self.pycache_count(), before)

    @staticmethod
    def pycache_count():
        return sum(1 for _root, dirs, _files in os.walk(os.path.join(REPO, "onceburned"))
                   if "__pycache__" in dirs)


if __name__ == "__main__":
    unittest.main()
