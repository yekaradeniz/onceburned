"""git-blanket: no `git add -A`, `git add .`, `git add -f`, or `git push --force`.

The burn: `git add -A` stages files nobody looked at. In one repository that
is how 976 files and several live tokens piled up in a single commit. `git add
-f` overrides .gitignore, which is where the credential files are listed. A
force push overwrites commits already on the server: in a repository where an
automation pushes its own state every day, one force push deletes those
commits without a trace.
"""
from .. import shell
from ..core import Finding

ID = "git-blanket"
EVENT = "PreToolUse"
TOOLS = ("Bash",)
DEFAULT_MODE = "block"


def check(ctx):
    for sub, rest, args, _folder in shell.git_calls(shell.command_only(ctx.command)):
        flags = [a for a in args if a.startswith("-")]
        if sub == "add":
            if "-A" in flags or "--all" in flags or "." in rest:
                return Finding(
                    "`git add {}` stages files nobody looked at, credential files included. "
                    "Run `git status --short`, then stage each path by name.".format(
                        "." if "." in rest else "-A"),
                    detail="git add all")
            if "-f" in flags or "--force" in flags:
                return Finding(
                    "`git add -f` overrides .gitignore. Those files are ignored on purpose "
                    "and some of them hold credentials. If the file belongs in git, remove "
                    "the secret from it and un-ignore it.",
                    detail="git add -f")
        if sub == "push":
            forced = [f for f in flags
                      if f == "-f" or f == "--force" or (f.startswith("-") and not f.startswith("--")
                                                         and "f" in f[1:])]
            if forced:
                return Finding(
                    "`git push {}` overwrites commits already on the server, including ones "
                    "pushed by other people or by automation since your last fetch. Run `git "
                    "pull --rebase` and push normally. If history really must be rewritten, "
                    "`--force-with-lease` refuses when the server has commits you have not "
                    "seen.".format(forced[0]),
                    detail="git push " + forced[0])
    return None
