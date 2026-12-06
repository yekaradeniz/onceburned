"""wait-loop: no background `while`/`until ... sleep` loop without a time limit.

The burn: a background command never times out. A loop written as "wait until
the judges finish" ran for 21 hours because the condition never came true. A
replay of one month of sessions found that 76 of 424 background shell calls
were wait loops with no limit. A foreground loop is ended by the tool's own
timeout, so only background commands are checked.
"""
import re

from .. import shell
from ..core import Finding

ID = "wait-loop"
EVENT = "PreToolUse"
TOOLS = ("Bash",)
DEFAULT_MODE = "block"

# Quoted text is not stripped: `bash -c '...'` and `ssh host '...'` run their loop too.
WAIT_LOOP = re.compile(
    r"(^|[\s;&|(){}'\"])(while|until)\s[\s\S]*?\bdo\b[\s\S]*?\bsleep\b[\s\S]*?\bdone\b")
TIME_LIMIT = re.compile(r"\bSECONDS\b|\bg?timeout\s+-?\w|date\s+\+%s")


def check(ctx):
    if ctx.tool_input.get("run_in_background") not in (True, "true"):
        return None
    raw = ctx.command
    if not WAIT_LOOP.search(shell.command_only(raw)) or TIME_LIMIT.search(raw):
        return None
    return Finding(
        "this background command waits in a while/until loop with no time limit. A "
        "background command never times out, so if the condition never comes true the loop "
        "runs until someone notices. Put a limit in the loop, for example\n"
        "  until <condition> || [ $SECONDS -gt 1800 ]; do sleep 20; done\n"
        "and stop the watcher when the job it watches stops.",
        detail=raw[:200])
