"""same-call-commit: stage in one call, commit in the next.

The burn: a hook that reads the staged diff runs before the command does. When
one command both stages and commits (`git add x && git commit`, or `git commit
-am`), the diff does not exist yet at the moment it is checked, so the
staged-secret rule sees nothing and the secret goes through. This rule exists
so that one can work.
"""
from .. import shell
from ..core import Finding

ID = "same-call-commit"
EVENT = "PreToolUse"
TOOLS = ("Bash",)
DEFAULT_MODE = "block"

TAKES_VALUE = frozenset(("-m", "--message", "-F", "--file", "-C", "--reuse-message",
                         "-c", "--reedit-message", "--author", "--date", "-t", "--template"))


def commits_all(rest):
    """True when the commit stages tracked changes itself: -a, --all, or a cluster like -am."""
    skip = False
    for word in rest:
        if skip:
            skip = False
        elif word in TAKES_VALUE:
            skip = True
        elif word == "--all" or (word[:1] == "-" and word[1:2] != "-"
                                 and word[1:].isalpha() and "a" in word[1:]):
            return True
    return False


def check(ctx):
    adds = commits = stages_itself = False
    for sub, rest, _args, _folder in shell.git_calls(shell.command_only(ctx.command)):
        if sub == "add":
            adds = True
        elif sub == "commit":
            commits = True
            stages_itself = stages_itself or commits_all(rest)
    if commits and (adds or stages_itself):
        return Finding(
            "stage in one call and commit in the next. The staged diff is scanned for "
            "secrets before a command runs, so a command that stages and commits together "
            "is never scanned.",
            detail=ctx.command.strip()[:160])
    return None
