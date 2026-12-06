"""The Stop rules: what the last message says, checked against what the session did."""
import unittest

from helpers import GuardTest, human, ran, result, said, used


class PromiseStop(GuardTest):
    def test_blocks_a_turn_that_ends_on_a_promise(self):
        for text in ("Most findings are minor. I'm continuing with the rest now.",
                     "Got it. Let me check the logs.",
                     "Kalan bulguların çoğu düşük ağırlıklı. Devam ediyorum."):
            with self.subTest(text=text):
                self.assertBlocked(self.stop([human("go"), said(text)]), "promise-stop")

    def test_allows_a_report_a_handoff_and_running_work(self):
        for text in ("Done. Three files changed and the suite ran clean.",
                     "Once you say yes, I'll run the migration.",
                     "The build is running in the background; I'll check it when it finishes.",
                     "Onaylarsan başlatacağım."):
            with self.subTest(text=text):
                self.assertAllowed(self.stop([human("go"), said(text)]))

    def test_allows_a_promise_when_background_work_was_launched(self):
        self.assertAllowed(self.stop([
            human("go"), ran("npm run build", background=True), result(text="started"),
            said("I'm running the build now.")]))

    def test_does_not_block_twice_in_a_row(self):
        records = [human("go"), said("I'm continuing now.")]
        self.assertBlocked(self.stop(records), "promise-stop")
        self.assertAllowed(self.stop(records, stop_hook_active=True))

    def test_a_promise_inside_code_is_not_a_promise(self):
        self.assertAllowed(self.stop([human("go"), said(
            "The log line reads `I'm starting now`. That is the bug.")]))


class UnprovenDone(GuardTest):
    def test_warns_when_no_test_ever_ran(self):
        note = self.assertWarned(self.stop([
            human("fix it"), used("Edit", {"file_path": "/repo/src/app.py"}),
            said("Fixed the off-by-one. All tests pass.")]), "unproven-done")
        self.assertIn("no test command ran", note)

    def test_warns_when_a_file_changed_after_the_run(self):
        note = self.assertWarned(self.stop([
            human("fix it"), ran("pytest -q"), result(text="12 passed"),
            used("Edit", {"file_path": "/repo/src/app.py"}),
            said("Done, the tests pass.")]), "unproven-done")
        self.assertIn("app.py was edited after the last test run", note)

    def test_warns_when_the_last_run_failed(self):
        note = self.assertWarned(self.stop([
            human("fix it"), used("Edit", {"file_path": "/repo/a.py"}),
            ran("npm test"), result(text="1 failing", failed=True),
            said("All 40 tests pass now.")]), "unproven-done")
        self.assertIn("came back as an error", note)

    def test_allows_a_claim_backed_by_a_run_after_the_last_edit(self):
        for command in ("pytest -q", "npm test", "npm run test:unit", "go test ./...",
                        "cargo test", "node --test tests/", "make check", "./run_tests.sh",
                        "python3 -m unittest discover -s tests"):
            with self.subTest(command=command):
                self.assertAllowed(self.stop([
                    human("fix it"), used("Edit", {"file_path": "/repo/a.py"}),
                    ran(command), result(text="ok"), said("All tests pass.")]))

    def test_a_run_from_an_earlier_turn_counts_if_nothing_changed_since(self):
        self.assertAllowed(self.stop([
            human("run the tests"), ran("pytest"), result(text="ok"), said("Ran them."),
            human("so are we good?"), said("Yes, the tests pass.")]))

    def test_handing_work_to_a_subagent_counts_as_evidence(self):
        self.assertAllowed(self.stop([
            human("fix it"), used("Agent", {"prompt": "fix and run the tests"}),
            said("The agent reports that all tests pass.")]))

    def test_plans_conditions_and_denials_are_not_claims(self):
        for text in ("Once the tests pass I will open the PR for you to review.",
                     "Make sure the build succeeds before you merge.",
                     "The tests should pass, but I have not run them.",
                     "Do the tests pass on your machine?",
                     "I could not run the suite, so I do not know whether the tests pass.",
                     "The log said `all tests pass` last week.",
                     "Renamed the helper and updated two imports."):
            with self.subTest(text=text):
                self.assertAllowed(self.stop([
                    human("go"), used("Edit", {"file_path": "/repo/a.py"}), said(text)]))

    def test_passes_as_an_ordinary_verb_is_not_a_claim(self):
        for text in ("This test passes a null value to the parser.",
                     "The spec passes arguments by reference.",
                     "The test passed in an empty list.",
                     "Each test passes its own fixture.",
                     "The CI config makes sure tests pass on every push.",
                     "The function passes the build context to the worker.",
                     "Added 3 tests for the edge cases.",
                     "The tests failed with 2 errors."):
            with self.subTest(text=text):
                self.assertAllowed(self.stop([
                    human("go"), used("Edit", {"file_path": "/repo/a.py"}), said(text)]))

    def test_shapes_that_raised_false_alarms_in_the_transcript_replay(self):
        for text in ("The rule reads: \"Tests pass\" needs a run in the same turn.",
                     "Probe 2 passed: both brief files exist beside the script.",
                     "The new ink limit fails on a padded line where the room test passes."):
            with self.subTest(text=text):
                self.assertAllowed(self.stop([
                    human("go"), used("Edit", {"file_path": "/repo/a.py"}), said(text)]))

    def test_editing_a_note_after_the_run_does_not_make_it_stale(self):
        for path in ("/repo/README.md", "/home/me/.claude/projects/x/memory/note.md",
                     "/repo/.claude/launch.json", "/repo/docs/plan.txt"):
            with self.subTest(path=path):
                self.assertAllowed(self.stop([
                    human("go"), used("Edit", {"file_path": "/repo/a.py"}, tool_id="e1"),
                    ran("pytest"), result(text="ok"),
                    used("Write", {"file_path": path}, tool_id="e2"),
                    said("19 tests passed.")]))

    def test_the_many_ways_to_say_it(self):
        for text in ("All 703 tests pass.", "703 tests, 0 failures.", "Tests are green.",
                     "Ran the suite: 52 passed.", "I ran the tests and they all passed.",
                     "All tests are passing now.", "Tests pass locally.",
                     "Everything compiles cleanly.", "Type check passes.", "No lint errors."):
            with self.subTest(text=text):
                self.assertWarned(self.stop([
                    human("go"), used("Edit", {"file_path": "/repo/a.py"}), said(text)]),
                    "unproven-done")

    def test_reading_or_searching_test_files_is_not_running_them(self):
        for command in ("cat tests/test_app.py", "grep -rn pytest .", "mkdir tests",
                        "ls tests/", "git commit -m 'run the tests'", "echo npm test"):
            with self.subTest(command=command):
                self.assertWarned(self.stop([
                    human("go"), used("Edit", {"file_path": "/repo/a.py"}),
                    ran(command), result(text="ok"), said("All tests pass.")]), "unproven-done")

    def test_each_kind_of_claim_needs_its_own_kind_of_run(self):
        records = [human("go"), used("Edit", {"file_path": "/repo/a.ts"}),
                   ran("npx eslint ."), result(text="clean")]
        self.assertAllowed(self.stop(records + [said("Lint is clean.")]))
        note = self.assertWarned(self.stop(records + [said("Lint is clean and the build succeeds.")]),
                                 "unproven-done")
        self.assertIn("no build command ran", note)
        self.assertNotIn("lint command", note)

    def test_turkish_claims(self):
        self.assertWarned(self.stop([
            human("düzelt"), used("Edit", {"file_path": "/repo/a.py"}),
            said("Düzelttim, testler geçti.")]), "unproven-done")

    def test_warn_mode_never_blocks_however_often_it_fires(self):
        records = [human("go"), used("Edit", {"file_path": "/repo/a.py"}), said("All tests pass.")]
        for _ in range(6):
            self.assertWarned(self.stop(records), "unproven-done")

    def test_block_mode_blocks(self):
        self.set_modes({"unproven-done": "block"})
        self.assertBlocked(self.stop([
            human("go"), used("Edit", {"file_path": "/repo/a.py"}), said("All tests pass.")]),
            "unproven-done")


if __name__ == "__main__":
    unittest.main()
