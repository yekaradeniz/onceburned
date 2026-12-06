"""The PreToolUse rules: each one blocks the burn and lets the lookalike through."""
import os
import unittest

from helpers import GuardTest


class SecretPrint(GuardTest):
    def test_blocks_printing_a_credential_file(self):
        for command in ("cat .env", "head -5 config/.env.production", "tail ~/.netrc",
                        "cd app && cat .env | wc -l", "bash -c 'cat .env'",
                        "sudo cat secrets/api.txt", "grep TOKEN .env",
                        "sed -n 1,5p service-account-prod.json", "base64 id_ed25519"):
            with self.subTest(command=command):
                self.assertBlocked(self.bash(command), "secret-print")

    def test_blocks_the_read_tool_on_a_credential_file(self):
        self.assertBlocked(self.read("/repo/.env"), "secret-print")
        self.assertBlocked(self.read("/home/me/.ssh/id_rsa"), "secret-print")

    def test_allows_templates_names_only_searches_and_sourcing(self):
        for command in ("cat .env.example", "cat id_rsa.pub", "grep -l TOKEN .env",
                        "grep -c = .env", "set -a; . ./.env; set +a", "cut -d= -f1 .env",
                        "cat README.md", "echo 'never cat .env' >> notes.md",
                        "ls -la .env", "cat environment.md"):
            with self.subTest(command=command):
                self.assertAllowed(self.bash(command))
        self.assertAllowed(self.read("/repo/.env.example"))
        self.assertAllowed(self.read("/repo/src/app.py"))

    def test_a_heredoc_that_only_mentions_the_command_is_data(self):
        self.assertAllowed(self.bash("cat > notes.md <<EOF\nrun cat .env to see it\nEOF"))


class GitBlanket(GuardTest):
    def test_blocks_staging_everything(self):
        for command in ("git add -A", "git add --all", "git add .", "git -C sub add .",
                        "git status && git add -A", "git add -f build/out.js"):
            with self.subTest(command=command):
                self.assertBlocked(self.bash(command), "git-blanket")

    def test_blocks_a_force_push(self):
        for command in ("git push --force", "git push -f origin main", "git push origin main --force"):
            with self.subTest(command=command):
                self.assertBlocked(self.bash(command), "git-blanket")

    def test_allows_named_paths_and_the_lease_form(self):
        for command in ("git add src/app.py", "git add -u", "git add ./src/app.py",
                        "git push", "git push --force-with-lease", "git push origin main",
                        "echo 'git add -A is banned'", "git commit -m 'never git add .'",
                        "git log --follow -- file.py"):
            with self.subTest(command=command):
                self.assertAllowed(self.bash(command))


class SameCallCommit(GuardTest):
    def test_blocks_staging_and_committing_in_one_call(self):
        for command in ("git add a.py && git commit -m x", "git add a.py; git commit -m x",
                        "git commit -am 'fix'", "git commit -a -m fix", "git commit --all -m fix"):
            with self.subTest(command=command):
                self.assertBlocked(self.bash(command), "same-call-commit")

    def test_allows_each_step_alone(self):
        for command in ("git add a.py", "git commit -m 'add a'", "git commit --amend -m x",
                        "git commit -m 'a message with -a in it'",
                        "git add a.py && git status"):
            with self.subTest(command=command):
                self.assertAllowed(self.bash(command))


class StagedSecret(GuardTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")

    def stage(self, name, text):
        with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as handle:
            handle.write(text)
        self.git("add", name)

    def test_blocks_a_commit_whose_staged_diff_holds_a_token(self):
        token = "gh" + "p_" + "a1B2" * 9  # built in pieces: no scanner should flag this file
        self.stage("config.py", "TOKEN = '{}'\n".format(token))
        text = self.assertBlocked(self.bash("git commit -m config"), "staged-secret")
        self.assertIn("config.py: GitHub token", text)
        self.assertNotIn(token, text, "the message must never repeat the value")

    def test_blocks_a_private_key(self):
        self.stage("key.txt", "-----BEGIN RSA PRIVATE" + " KEY-----\nabc\n")
        self.assertBlocked(self.bash("git commit -m key"), "staged-secret")

    def test_allows_a_clean_diff_a_name_and_a_marked_line(self):
        self.stage("app.py", "token = os.environ['GITHUB_TOKEN']\n")
        self.assertAllowed(self.bash("git commit -m app"))
        token = "gh" + "p_" + "a1B2" * 9
        self.stage("fixture.py", "FAKE = '{}'  # onceburned-allow\n".format(token))
        self.assertAllowed(self.bash("git commit -m fixture"))

    def test_other_git_commands_do_not_scan(self):
        self.stage("config.py", "KEY = 'AKIA" + "ABCDEFGHIJKLMNOP'\n")
        self.assertAllowed(self.bash("git status"))
        self.assertBlocked(self.bash("git commit -m x"), "staged-secret")


class WaitLoop(GuardTest):
    LOOP = "until [ -f done.txt ]; do sleep 20; done"

    def test_blocks_a_background_loop_with_no_limit(self):
        self.assertBlocked(self.bash(self.LOOP, background=True), "wait-loop")
        self.assertBlocked(self.bash("while pgrep build; do sleep 5; done; echo ok",
                                     background=True), "wait-loop")

    def test_allows_a_limit_and_a_foreground_loop(self):
        self.assertAllowed(self.bash(self.LOOP))
        self.assertAllowed(self.bash(
            "until [ -f done.txt ] || [ $SECONDS -gt 1800 ]; do sleep 20; done", background=True))
        self.assertAllowed(self.bash("timeout 600 bash -c '{}'".format(self.LOOP), background=True))
        self.assertAllowed(self.bash("npm run dev", background=True))


class InplaceEdit(GuardTest):
    def test_blocks_in_place_edits(self):
        for command in ("sed -i '' 's/a/b/' file.py", "sed -i.bak s/a/b/ file.py",
                        "sed -Ei 's/a/b/' f", "gsed --in-place s/a/b/ f",
                        "perl -pi -e 's/a/b/' f", "perl -i.bak -pe 's/a/b/' f",
                        "bash -c \"sed -i '' 's/a/b/' f\"", "cd src && sed -i s/a/b/ f"):
            with self.subTest(command=command):
                self.assertBlocked(self.bash(command), "inplace-edit")

    def test_allows_read_only_use_and_mentions(self):
        for command in ("sed -n '1,5p' file.py", "sed 's/a/b/' in > out", "sed -E 's/-i/x/' f",
                        "perl -ne 'print if /i/' f", "perl -e 'print 1' -i",
                        "grep -i 'sed -i' notes.md", "echo \"do not use sed -i\"",
                        "git commit -m 'replace sed -i with Edit'"):
            with self.subTest(command=command):
                self.assertAllowed(self.bash(command))


if __name__ == "__main__":
    unittest.main()
