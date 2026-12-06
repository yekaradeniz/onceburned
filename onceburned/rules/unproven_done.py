"""unproven-done: no "tests pass" without a test run after the last edit.

The burn: "All tests pass." is the cheapest sentence to write and the most
expensive one to believe. This rule reads the session and checks the claim
against what actually ran. It objects in three cases:

  1. The message claims a check passed, and no such check ran in the session.
  2. The check ran, but a file was edited after it. The result is stale.
  3. The last run of that check came back as an error.

It covers four kinds of claim: tests, build, lint, type check.

This rule is new in onceburned. The other rules were replayed against months
of real transcripts before they shipped; this one has no such record yet, so
it ships in warn mode: the person sees a note and nothing is blocked. Set it
to "escalate" or "block" in the config once you trust it.

It is deliberately lenient about what counts as evidence. Any shell command
that looks like the check counts, and so does handing work to a subagent,
which may have run the check itself. A false alarm costs more trust than a
miss.
"""
import os
import re

from .. import shell, transcript
from ..core import Finding

ID = "unproven-done"
EVENT = "Stop"
TOOLS = ()
DEFAULT_MODE = "warn"

SENTENCE_SPLIT = re.compile(r"(?<=[.!?\n])\s+")

# A claim is a statement of fact in the present or past. Each kind maps to the
# sentence shapes that state it.
#
# "passes" is also an ordinary verb: "this test passes a null value to the
# parser" says nothing about a result. So the verb must end the thought: it is
# followed by the end of the sentence, punctuation, or an adverb, never by an
# object.
PASS = r"(?:pass(?:es|ed|ing)?|green|succeed(?:s|ed)?)"
ENDS = (r"(?=\s*(?:$|[.,;:!)\]]|(?:now|again|locally|cleanly|successfully|here|too|as well|on"
        r"|with|after|and|but|so|for me|in ci|in \d|under|across)\b))")
CLAIMS = {
    "tests": re.compile(
        r"\b(?:tests?|specs?|test suite|suite)(?: are| is| all| now| still)* " + PASS + ENDS +
        r"|\b\d[\d,]* (?:tests?|specs?) (?:pass(?:ed|ing)?|green)" + ENDS +
        r"|\b0 fail(?:ed|ures?|ing)\b"
        r"|\btestler(?:in)?(?: hepsi| tamamı)? geç(?:ti|iyor)\b|\b\d+ test(?:in \S+)? geçti\b",
        re.I),
    "build": re.compile(
        r"\b(?:the )?build(?: is| now| still)* (?:" + PASS + r"|works|clean)" + ENDS +
        r"|\bcompiles (?:cleanly|successfully|without errors?|fine)\b"
        r"|\bbuilds (?:cleanly|successfully|without errors?|fine)\b"
        r"|\bbuild (?:başarılı|geçti)\b|\bderleme (?:başarılı|geçti)\b",
        re.I),
    "lint": re.compile(
        r"\b(?:the )?lint(?:er|ing)?(?: is| now| checks?)* (?:" + PASS + r"|clean)" + ENDS +
        r"|\bno lint(?:er|ing)? (?:errors?|warnings?|issues?)\b",
        re.I),
    "types": re.compile(
        r"\b(?:the )?type[- ]?check(?:s|ing|er)?(?: is| now)* (?:" + PASS + r"|clean)" + ENDS +
        r"|\bno type errors?\b",
        re.I),
}
# "I ran the tests and they all passed": the subject is a pronoun, so the
# sentence must name tests somewhere for this to count.
TESTS_NAMED = re.compile(r"\b(?:tests?|specs?|suite|fail(?:ed|ures?|ing)?)\b", re.I)
# A bare count needs the same anchor: "52 passed" in a sentence about the suite
# is a test result, "Probe 2 passed" is not.
PRONOUN_PASS = re.compile(
    r"\b(?:they|all of them|everything|all|\d[\d,]*)(?: all)? pass(?:ed|es)?" + ENDS, re.I)
# Quoted text is someone else's words: a log line, a draft, the rule itself.
QUOTED = re.compile(r"\"[^\"\n]{0,400}\"|“[^”\n]{0,400}”")
# Editing a note does not make a test result stale. Editing code or config may.
NOT_CODE = re.compile(r"\.(md|mdx|markdown|txt|rst|adoc)$|(^|/)\.claude/|(^|/)memory/", re.I)

# A sentence with one of these is a plan, a condition or an instruction, not a
# claim: "once tests pass", "make sure the build succeeds", "tests should pass".
NOT_A_CLAIM = re.compile(
    r"\b(should|would|could|might|may|will|must|need(s|ed)? to|have to|has to|going to|want(s)? to"
    r"|if|once|when|where|while|whereas|until|unless|before|after|whether|makes? sure|making sure|ensur(e|es|ed|ing)"
    r"|verif(y|ies) that|checks? that"
    r"|confirm that|expect(ed|s)?|hopefully|please|so that|in order to|to (see|check|confirm|verify)"
    r"|did(n'?t| not)|have(n'?t| not)|has(n'?t| not)|can(not|'?t)|could(n'?t| not)|without running"
    r"|not (run|yet)|unable|fail(s|ed|ing|ure)?s? (to|when|because)|you can|you should|run .{0,40} to)\b"
    r"|\?"
    r"|\b(geçmeli|geçerse|geçince|geçene kadar|emin ol|koşmadım|çalıştırmadım|koşamadım)\b",
    re.I)

# Shell commands that count as running each kind of check.
EVIDENCE = {
    "tests": re.compile(
        r"\b(py\.?test|unittest|tox|nox|jest|vitest|mocha|ava|jasmine|karma|playwright|cypress"
        r"|rspec|minitest|phpunit|pest|ctest|gtest|nextest|behave|cucumber)\b"
        r"|\b(go|cargo|swift|dotnet|bun|deno|mix|flutter|dart|bazel|zig|lein|sbt|stack|cabal) test\b"
        r"|\bnode\s+(\S+\s+)*--test\b"
        r"|\b(npm|pnpm|yarn|bun|make|just|task|rake|gradle|gradlew|mvn|mvnw|ant|invoke|poetry run|uv run|hatch run)\b.*\b(test|tests|spec|check|verify|ci)\b"
        r"|\bxcodebuild\b.*\btest\b"
        r"|(^|[\s/])(run[-_]?)?tests?(\.\w+)?(\s|$)|\btest[-_:.]\w+",
        re.I),
    "build": re.compile(
        r"\b(build|compile|tsc|webpack|rollup|esbuild|vite|xcodebuild|gcc|g\+\+|clang|javac|cmake|ninja"
        r"|bundle|assemble|package)\b|\bmake\b|\bcargo (build|check|run)\b|\bgo (build|run|install|vet)\b"
        r"|\b(gradle|gradlew|mvn|mvnw)\b|\bdotnet (build|publish)\b|\bswift build\b",
        re.I),
    "lint": re.compile(
        r"\b(lint|eslint|ruff|flake8|pylint|clippy|golangci|rubocop|biome|stylelint|shellcheck"
        r"|ktlint|swiftlint|prettier|black|gofmt|rustfmt|standard|xo|hadolint|yamllint)\b",
        re.I),
    "types": re.compile(
        r"\b(tsc|mypy|pyright|pyre|pytype|typecheck|type-check|flow|sorbet|steep)\b"
        r"|\bcargo check\b|\bgo (vet|build)\b|\b(vue-tsc|svelte-check)\b",
        re.I),
}
# Commands that read, search or move files. They can name a check, never run one.
INERT = frozenset(("cat", "bat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg",
                   "ag", "ack", "ls", "find", "fd", "tree", "stat", "wc", "sed", "awk", "cut",
                   "sort", "uniq", "diff", "echo", "printf", "mkdir", "touch", "cp", "mv", "rm",
                   "chmod", "cd", "pwd", "git", "open", "code", "which", "type", "file"))
# Work handed off may have run the check itself.
DELEGATION_TOOLS = frozenset(("Agent", "Task", "Workflow"))
CHECK_TOOL_NAME = re.compile(r"test|build|lint|typecheck|diagnos", re.I)


def claims_in(text):
    """The kinds of check the message claims passed, with the sentence that says so."""
    found = {}
    for sentence in SENTENCE_SPLIT.split(QUOTED.sub("", transcript.prose(text))):
        if not sentence.strip() or NOT_A_CLAIM.search(sentence):
            continue
        for kind, shape in CLAIMS.items():
            if kind not in found and shape.search(sentence):
                found[kind] = " ".join(sentence.split())[:160]
        if "tests" not in found and TESTS_NAMED.search(sentence) and PRONOUN_PASS.search(sentence):
            found["tests"] = " ".join(sentence.split())[:160]
    return found


def is_evidence(step, kind):
    if step.kind != "tool":
        return False
    if step.name != "Bash":
        return step.name in DELEGATION_TOOLS or bool(CHECK_TOOL_NAME.search(step.name))
    command = shell.command_only(step.input.get("command") or "")
    # Reading a test file is not running it: `cat tests/test_app.py` and `grep
    # pytest` name the check without doing it, so those stages do not count.
    return any(os.path.basename(found[0]) not in INERT and EVIDENCE[kind].search(" ".join(found))
               for found in shell.each_stage(command))


def verdict(found, kind):
    """None when the claim is backed, else a short reason it is not."""
    last_edit = last_run = None
    for index, step in enumerate(found):
        if step.kind != "tool":
            continue
        if step.name in transcript.EDIT_TOOLS:
            path = step.input.get("file_path") or step.input.get("notebook_path") or "a file"
            if not NOT_CODE.search(path):
                last_edit = (index, path)
        if is_evidence(step, kind):
            last_run = (index, step)
    if last_run is None:
        return "no {} command ran in this session".format(NOUN[kind])
    if last_run[1].failed:
        return "the last {} command came back as an error".format(NOUN[kind])
    if last_edit is not None and last_edit[0] > last_run[0]:
        return "{} was edited after the last {} run, so that result is stale".format(
            last_edit[1].rsplit("/", 1)[-1], NOUN[kind])
    return None


NOUN = {"tests": "test", "build": "build", "lint": "lint", "types": "type check"}


def check(ctx):
    found = transcript.steps(ctx.transcript_path)
    text, _turn = transcript.last_message(found)
    if not text:
        return None
    problems = []
    for kind, sentence in claims_in(text).items():
        reason = verdict(found, kind)
        if reason:
            problems.append((sentence, reason))
    if not problems:
        return None
    lines = "\n".join("  - \"{}\": {}.".format(sentence, reason) for sentence, reason in problems)
    return Finding(
        "the last message states a result the session does not back up:\n{}\n"
        "Run the check now and report what it printed, or say plainly that it was not "
        "run.".format(lines),
        detail="; ".join(reason for _sentence, reason in problems))
