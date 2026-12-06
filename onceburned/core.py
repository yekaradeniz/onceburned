"""Shared plumbing: the hook payload, rule modes, the log, per-session state.

Python 3.8+ and the standard library only. A hook that needs an install step
is a hook that silently does not run.
"""
import datetime
import json
import os
import time

MODES = ("block", "escalate", "warn", "off")

# A warning in "escalate" mode becomes a block once it has been shown this many
# times in one session, then at most once per ESCALATE_EVERY seconds.
ESCALATE_AFTER = 3
ESCALATE_EVERY = 3600
STATE_KEEP_SECONDS = 2 * 86400
LOG_MAX_BYTES = 1_000_000


class Finding:
    """What a rule returns when it objects. `message` is shown; `detail` is logged."""

    def __init__(self, message, detail=""):
        self.message = message
        self.detail = detail


class Context:
    """One hook call. Rules read from it and never write to it."""

    def __init__(self, payload):
        self.payload = payload
        self.event = payload.get("hook_event_name") or ""
        self.tool_name = payload.get("tool_name") or ""
        self.tool_input = payload.get("tool_input") or {}
        self.cwd = payload.get("cwd") or os.getcwd()
        self.session_id = payload.get("session_id") or ""
        self.transcript_path = payload.get("transcript_path") or ""

    @property
    def command(self):
        """The raw Bash command, or an empty string for any other tool."""
        if self.tool_name != "Bash":
            return ""
        return self.tool_input.get("command") or ""


def home():
    """Where the log and the per-session state live."""
    return os.environ.get("ONCEBURNED_HOME") or os.path.expanduser("~/.claude/onceburned")


def load_modes(cwd, defaults):
    """Rule id -> mode. The project file wins over the user file, which wins over defaults.

    A config file that cannot be read, or a mode that is not one of MODES, is
    ignored: a typo must not switch a guard off without anyone noticing.
    """
    modes = dict(defaults)
    paths = [os.path.expanduser("~/.claude/onceburned.json"),
             os.path.join(cwd or "", ".claude", "onceburned.json")]
    override = os.environ.get("ONCEBURNED_CONFIG")
    if override:
        paths = [override]
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                rules = json.load(handle).get("rules") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(rules, dict):
            continue
        for rule_id, mode in rules.items():
            if rule_id in modes and mode in MODES:
                modes[rule_id] = mode
    return modes


def log(rule_id, action, detail):
    """One line per finding, so "how often did this rule fire" is a countable number."""
    path = os.path.join(home(), "log.jsonl")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > LOG_MAX_BYTES:
            os.remove(path)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "at": datetime.datetime.now().isoformat(timespec="seconds"),
                "rule": rule_id,
                "action": action,
                "detail": (detail or "")[:300],
            }) + "\n")
    except OSError:
        pass


def _state_path(session_id, rule_id):
    safe = "".join(c for c in (session_id or "nosession") if c.isalnum() or c in "-_")[:40]
    return os.path.join(home(), "state", "{}.{}.json".format(safe or "nosession", rule_id))


def sweep_state(now=None):
    """Delete this tool's own state files older than STATE_KEEP_SECONDS. Files only,
    this folder only: a session that ended never comes back for its counters."""
    folder = os.path.join(home(), "state")
    now = now or time.time()
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        try:
            if name.endswith(".json") and os.path.isfile(path) \
                    and now - os.path.getmtime(path) > STATE_KEEP_SECONDS:
                os.remove(path)
        except OSError:
            pass


def should_escalate(session_id, rule_id, now=None):
    """Record one more warning for this rule in this session. True when the warning
    has now been shown ESCALATE_AFTER times and no block was issued in the last
    ESCALATE_EVERY seconds: a note nobody acts on is not a protection."""
    now = now or time.time()
    path = _state_path(session_id, rule_id)
    try:
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
        shown, last_block = int(state.get("shown", 0)), float(state.get("last_block", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        shown, last_block = 0, 0.0
    shown += 1
    escalate = shown >= ESCALATE_AFTER and now - last_block >= ESCALATE_EVERY
    if escalate:
        last_block = now
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"shown": shown, "last_block": last_block}, handle)
    except OSError:
        pass
    return escalate
