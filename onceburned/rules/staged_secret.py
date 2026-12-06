"""staged-secret: no git commit while the staged diff holds a credential value.

The burn: a secret that reaches git history is public the moment the branch is
pushed, and removing it means rewriting history for everyone. This rule reads
the staged diff before the commit runs and stops the commit if an added line
has the shape of a live credential. The message names the file and the kind of
credential. It never prints the value.
"""
import os
import re
import subprocess

from .. import shell
from ..core import Finding

ID = "staged-secret"
EVENT = "PreToolUse"
TOOLS = ("Bash",)
DEFAULT_MODE = "block"

# A line carrying this marker is skipped, so a test fixture or a documented
# example can still be committed. Never put it on a line with a real secret.
ALLOW_MARKER = "onceburned" + "-allow"

# Value shapes, not names: a line that only names a variable does not match.
# One-letter classes such as [t] and [X] keep each prefix from appearing whole
# in this file, so a simpler prefix scanner does not flag the scanner itself.
SHAPES = (
    ("GitHub token", re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}|github_pa[t]_[0-9A-Za-z_]{50,}")),
    ("Slack token", re.compile(r"xox[abprs]-[0-9A-Za-z-]{20,}")),
    ("Google OAuth client secret", re.compile(r"GOCSP[X]-[0-9A-Za-z_-]{20,}")),
    ("Google OAuth token", re.compile(r"1//0[0-9A-Za-z_-]{30,}|ya29\.[0-9A-Za-z_-]{20,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("AWS access key", re.compile(r"(?<![A-Z0-9])(AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])")),
    ("Anthropic API key", re.compile(r"sk-ant-[0-9A-Za-z_-]{20,}")),
    ("OpenAI API key", re.compile(r"sk-(proj-)?[0-9A-Za-z_-]{40,}")),
    ("Stripe live key", re.compile(r"[sr]k_live_[0-9A-Za-z]{20,}")),
    ("Meta access token", re.compile(r"(?<![A-Za-z0-9+/])EAA[0-9A-Za-z]{100,}(?![A-Za-z0-9+/])")),
    ("Atlassian token", re.compile(r"ATAT[T][0-9A-Za-z_=-]{20,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE[ ]KEY-----")),
)
# An image embedded as base64 is data. Unskipped, it reads as dozens of tokens.
BASE64_DATA_URI = re.compile(r"data:[\w/+.-]+;base64,[A-Za-z0-9+/=]+")
MAX_HITS = 10


def scan_diff(diff_text):
    """(file, kind of credential) for each added line that holds a credential value."""
    hits, current = [], "(unknown file)"
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            continue
        if not line.startswith("+") or line.startswith("+++") or ALLOW_MARKER in line:
            continue
        cleaned = BASE64_DATA_URI.sub("data:", line)
        for kind, shape in SHAPES:
            if shape.search(cleaned):
                hits.append((current, kind))
                break
        if len(hits) >= MAX_HITS:
            break
    return hits


def staged_diff(folder):
    try:
        done = subprocess.run(["git", "diff", "--cached", "--no-color"], cwd=folder,
                              capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def check(ctx):
    for sub, _rest, _args, folder in shell.git_calls(shell.command_only(ctx.command)):
        if sub != "commit":
            continue
        where = os.path.join(ctx.cwd, folder) if folder else ctx.cwd
        hits = scan_diff(staged_diff(where))
        if hits:
            lines = "\n".join("  - {}: {}".format(name, kind) for name, kind in hits)
            return Finding(
                "the staged diff holds credential values, so this commit would put live "
                "secrets into git history:\n{}\nUnstage the file (`git restore --staged "
                "<file>`), move the value into an ignored file such as .env, refer to it by "
                "name, and rotate the key if it was ever pushed. A line that only looks like "
                "a secret (a test fixture) can carry the marker `{}`.".format(lines, ALLOW_MARKER),
                detail="; ".join("{}: {}".format(name, kind) for name, kind in hits))
    return None
