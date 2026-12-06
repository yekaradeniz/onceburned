"""The one place tests get a temp folder, a config and a transcript.

Every test file imports this module, so the cleanup below holds however the
tests are started: the full run, one file, one test. tests/test_hygiene.py
fails if a test file skips this module or opens a temp folder on its own.

Cleanup has three layers:
  1. Each test's folder is removed when the test ends (addCleanup).
  2. The process's root folder is removed at exit (atexit).
  3. On import, roots older than one hour are removed. A run killed by a signal
     skips 1 and 2, so the next run picks up what it left. Own prefix only,
     folders only.
"""
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from onceburned import engine  # noqa: E402

PREFIX = "onceburned-test-"
STALE_SECONDS = 3600
_root = None


def sweep_stale(now=None, folder=None):
    """Remove this suite's own roots older than STALE_SECONDS. Returns how many."""
    folder = folder or tempfile.gettempdir()
    now = now or time.time()
    removed = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        path = os.path.join(folder, name)
        try:
            if name.startswith(PREFIX) and os.path.isdir(path) and not os.path.islink(path) \
                    and now - os.path.getmtime(path) > STALE_SECONDS:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
        except OSError:
            pass
    return removed


def root():
    """This process's single temp root, created on first use."""
    global _root
    if _root is None:
        _root = tempfile.mkdtemp(prefix=PREFIX)
        atexit.register(shutil.rmtree, _root, True)
    return _root


sweep_stale()


class GuardTest(unittest.TestCase):
    """A test with its own folder, its own state home and no user config."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=root())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        saved = {k: os.environ.get(k) for k in ("ONCEBURNED_HOME", "ONCEBURNED_CONFIG")}
        self.addCleanup(self._restore, saved)
        os.environ["ONCEBURNED_HOME"] = os.path.join(self.tmp, "home")
        # points at a file that does not exist: defaults apply, the user's own config is not read
        os.environ["ONCEBURNED_CONFIG"] = os.path.join(self.tmp, "config.json")

    @staticmethod
    def _restore(saved):
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def set_modes(self, modes):
        with open(os.environ["ONCEBURNED_CONFIG"], "w", encoding="utf-8") as handle:
            json.dump({"rules": modes}, handle)

    # --- payloads ---------------------------------------------------------

    def bash(self, command, background=False, cwd=None):
        tool_input = {"command": command}
        if background:
            tool_input["run_in_background"] = True
        return engine.decide({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                              "tool_input": tool_input, "cwd": cwd or self.tmp,
                              "session_id": "s1"})

    def read(self, path):
        return engine.decide({"hook_event_name": "PreToolUse", "tool_name": "Read",
                              "tool_input": {"file_path": path}, "cwd": self.tmp,
                              "session_id": "s1"})

    def stop(self, records, session_id="s1", stop_hook_active=False):
        path = os.path.join(self.tmp, "transcript-{}.jsonl".format(len(os.listdir(self.tmp))))
        with open(path, "w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record) + "\n")
        return engine.decide({"hook_event_name": "Stop", "transcript_path": path,
                              "cwd": self.tmp, "session_id": session_id,
                              "stop_hook_active": stop_hook_active})

    # --- reading the answer -----------------------------------------------

    def assertBlocked(self, answer, rule_id):
        self.assertIsNotNone(answer, "expected a block by {}, got silence".format(rule_id))
        text = (answer.get("hookSpecificOutput") or {}).get("permissionDecisionReason") \
            or answer.get("reason") or ""
        blocked = (answer.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny" \
            or answer.get("decision") == "block"
        self.assertTrue(blocked, "expected a block, got {}".format(answer))
        self.assertIn("[{}]".format(rule_id), text)
        return text

    def assertWarned(self, answer, rule_id):
        self.assertIsNotNone(answer, "expected a warning by {}, got silence".format(rule_id))
        self.assertNotEqual(answer.get("decision"), "block")
        self.assertNotEqual((answer.get("hookSpecificOutput") or {}).get("permissionDecision"), "deny")
        self.assertIn("[{}] warning".format(rule_id), answer.get("systemMessage") or "")
        return answer["systemMessage"]

    def assertAllowed(self, answer):
        self.assertIsNone(answer, "expected silence, got {}".format(answer))

    def git(self, *args):
        return subprocess.run(["git"] + list(args), cwd=self.tmp, capture_output=True,
                              text=True, check=True)


# --- transcript records, in the shape Claude Code writes them ----------------

def human(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def said(text):
    return {"type": "assistant", "message": {"role": "assistant",
                                             "content": [{"type": "text", "text": text}]}}


def ran(command, tool_id="t1", background=False):
    tool_input = {"command": command}
    if background:
        tool_input["run_in_background"] = True
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tool_id, "name": "Bash", "input": tool_input}]}}


def used(name, tool_input=None, tool_id="t9"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input or {}}]}}


def result(tool_id="t1", text="ok", failed=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": text, "is_error": failed}]}}
