"""inplace-edit: no `sed -i` or `perl -i` from the shell. Use the Edit tool.

The burn: an in-place stream edit changes a file with no diff shown and no
undo. In one four-day stretch it broke work nine times: a search pattern
recalled from memory that was not in the file, a multi-file script that
stopped halfway, a README rewrite that silently dropped a required
disclosure. A replay of 44,000 past shell commands found 275 real `sed -i` or
`perl -i` edits. The Edit tool fails loudly when its anchor is missing, shows
the change, and can be rewound.
"""
import os
import re

from .. import shell
from ..core import Finding

ID = "inplace-edit"
EVENT = "PreToolUse"
TOOLS = ("Bash",)
DEFAULT_MODE = "block"

SED_INPLACE = re.compile(r"^-[A-Za-z]*i|^--in-place")
# perl -i, -pi, -pi.bak, -i.bak. Not -M, -m, -I or -x, whose values may hold an i.
PERL_INPLACE = re.compile(r"^-(?![MmIx])[A-Za-z0-9]*i")


def inplace_tool(found):
    """'sed' or 'perl' when this stage edits a file in place, else None."""
    tool = os.path.basename(found[0])
    if tool in ("sed", "gsed"):
        # -e SCRIPT and -f FILE take a value; -n, -E, -r and -s do not hold an i
        return "sed" if any(SED_INPLACE.match(a) for a in found[1:]
                            if a.startswith("-") and not a.startswith("-e")) else None
    if tool == "perl":
        for arg in found[1:]:
            if not arg.startswith("-"):
                break  # first non-flag is the script file or code; later flags are its own
            if arg.startswith("-e") or arg.startswith("-E"):
                break  # the code follows; flags after it belong to the script
            if PERL_INPLACE.match(arg):
                return "perl"
    return None


def check(ctx):
    for found in shell.each_stage(shell.command_only(ctx.command)):
        tool = inplace_tool(found)
        if tool:
            return Finding(
                "this edits a file in place from the shell (`{} -i`). A shell edit shows no "
                "diff, cannot be rewound, and changes nothing without saying so when its "
                "pattern does not match. Use the Edit tool for this change.".format(tool),
                detail=ctx.command[:200])
    return None
