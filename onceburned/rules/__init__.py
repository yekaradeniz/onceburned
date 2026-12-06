"""The rules. One file each. Order matters only for which block is reported first.

A rule is a module with:
  ID            a short kebab-case name, used in the config and the log
  EVENT         "PreToolUse" or "Stop"
  TOOLS         for PreToolUse, the tool names it wants to see
  DEFAULT_MODE  "block", "escalate", "warn" or "off"
  check(ctx)    returns a core.Finding to object, or None

To add a rule: write the module, import it here, add it to ALL_RULES, and add
its tool names to the matcher in hooks/hooks.json if they are not there yet.
"""
from . import (git_blanket, inplace_edit, promise_stop, same_call_commit, secret_print,
               staged_secret, unproven_done, wait_loop)

ALL_RULES = (
    secret_print,
    git_blanket,
    same_call_commit,
    staged_secret,
    wait_loop,
    inplace_edit,
    promise_stop,
    unproven_done,
)
