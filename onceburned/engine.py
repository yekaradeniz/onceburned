"""Runs the rules for one hook call and prints the answer Claude Code expects."""
import json
import sys

from . import core
from .rules import ALL_RULES


def decide(payload):
    """The JSON to print for this payload, or None to stay silent and allow."""
    ctx = core.Context(payload)
    if ctx.event not in ("PreToolUse", "Stop"):
        return None
    # Claude Code is already continuing because a Stop hook blocked. Blocking
    # again here would loop forever.
    if ctx.event == "Stop" and payload.get("stop_hook_active"):
        return None

    modes = core.load_modes(ctx.cwd, {rule.ID: rule.DEFAULT_MODE for rule in ALL_RULES})
    core.sweep_state()
    warnings = []
    for rule in ALL_RULES:
        mode = modes.get(rule.ID, "off")
        if mode == "off" or rule.EVENT != ctx.event:
            continue
        if ctx.event == "PreToolUse" and ctx.tool_name not in rule.TOOLS:
            continue
        try:
            finding = rule.check(ctx)
        except Exception as error:  # one broken rule must not switch off the others
            core.log(rule.ID, "error", repr(error))
            continue
        if finding is None:
            continue
        blocking = mode == "block" or (
            mode == "escalate" and core.should_escalate(ctx.session_id, rule.ID))
        if blocking:
            core.log(rule.ID, "block", finding.detail)
            return _block(ctx.event, rule.ID, finding.message, escalated=(mode == "escalate"))
        core.log(rule.ID, "warn", finding.detail)
        warnings.append("onceburned [{}] warning: {}".format(rule.ID, finding.message))

    if not warnings:
        return None
    note = "\n".join(warnings)
    if ctx.event == "PreToolUse":
        # systemMessage reaches the person, additionalContext reaches the model
        return {"systemMessage": note,
                "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}
    return {"systemMessage": note}


def _block(event, rule_id, message, escalated):
    text = "BLOCKED by onceburned [{}]: {}".format(rule_id, message)
    if escalated:
        text += ("\nThis started as a warning. It was shown {} times in this session and "
                 "nothing changed, so it now blocks.".format(core.ESCALATE_AFTER))
    if event == "PreToolUse":
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": text,
        }}
    return {"decision": "block", "reason": text}


def main():
    """Entry point for the hook. Fails open: a guard must never be the reason a
    session stops working."""
    try:
        answer = decide(json.load(sys.stdin))
        if answer is not None:
            print(json.dumps(answer))
    except Exception as error:
        try:
            core.log("engine", "error", repr(error))
        except Exception:
            pass
    sys.exit(0)
