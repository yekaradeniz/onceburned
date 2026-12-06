"""secret-print: no command or file read that prints a credential file.

The burn: printing a credential file copies every secret in it into the
session transcript. Transcripts are plain text on disk and nothing sweeps
them. One audit found 520 copies of a single OAuth refresh token spread over
104 transcript files, all from "let me check the .env" moments. Rotating the
key did not remove one of them.
"""
import os
import re

from .. import shell
from ..core import Finding

ID = "secret-print"
EVENT = "PreToolUse"
TOOLS = ("Bash", "Read")
DEFAULT_MODE = "block"

# File names that hold live credentials by convention.
SECRET_FILE = re.compile(
    r"(^|/)\.env(\.[\w-]+)?$"
    r"|(^|/)[\w.-]+\.env$"
    r"|(^|/)\.netrc$|(^|/)\.npmrc$|(^|/)\.pypirc$"
    r"|(^|/)\.mcp\.json$"
    r"|(^|/)credentials(\.json)?$"
    r"|(^|/)service-account[\w.-]*\.json$"
    r"|(^|/)id_(rsa|dsa|ecdsa|ed25519)$"
    r"|\.(pem|p12|pfx|keystore)$"
    r"|(^|/)secrets?/[^/]+$"
)
# Templates carry names, not values.
TEMPLATE = re.compile(r"\.(example|sample|template|dist|defaults?)$|\.pub$", re.I)

PRINTERS = frozenset(("cat", "bat", "head", "tail", "less", "more", "strings", "xxd", "od",
                      "nl", "tac", "base64"))
SEARCHERS = frozenset(("grep", "egrep", "fgrep", "rg", "ag", "ack", "awk", "sed"))
# Flags that make a search print file names or counts instead of matching lines.
NAMES_ONLY = re.compile(r"^-[A-Za-z]*[lLcq][A-Za-z]*$|^--(files-with-matches|files-without-match|count|quiet|silent)$")

ADVICE = (
    "To use the values, load the file without printing it:\n"
    "  set -a; . ./.env; set +a\n"
    "To see which names it defines, print the names only:\n"
    "  cut -d= -f1 .env\n"
    "To check that one value exists:\n"
    "  [ -n \"$NAME\" ] && echo present"
)


def is_secret_file(path):
    path = (path or "").strip("'\"")
    return bool(SECRET_FILE.search(path)) and not TEMPLATE.search(path)


def check(ctx):
    if ctx.tool_name == "Read":
        path = ctx.tool_input.get("file_path") or ""
        if is_secret_file(path):
            return Finding(
                "reading {} puts every secret in it into this session's transcript, which is "
                "plain text on disk and outlives any key rotation.\n{}".format(
                    os.path.basename(path), ADVICE),
                detail="Read " + os.path.basename(path))
        return None

    for found in shell.each_stage(shell.command_only(ctx.command)):
        tool = os.path.basename(found[0])
        args = found[1:]
        targets = [a for a in args if not a.startswith("-") and is_secret_file(a)]
        if not targets:
            continue
        if tool in PRINTERS or (tool in SEARCHERS and not any(NAMES_ONLY.match(a) for a in args)):
            return Finding(
                "`{} {}` prints a credential file, which copies the secret into this session's "
                "transcript. Transcripts are plain text on disk and outlive any key "
                "rotation.\n{}".format(tool, os.path.basename(targets[0]), ADVICE),
                detail="{} {}".format(tool, os.path.basename(targets[0])))
    return None
