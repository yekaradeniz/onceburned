"""Reads the session transcript: what Claude said and did, in order.

The transcript is a JSONL file Claude Code writes as the session runs. Its
format is not a public contract, so every read here is defensive: a record
this module does not understand is skipped, and a transcript it cannot read
yields an empty result, which every rule treats as "nothing to object to".
"""
import json
import os
import re

TAIL_BYTES = 4 * 1024 * 1024
FENCED_CODE = re.compile(r"```.*?```", re.S)
INLINE_CODE = re.compile(r"`[^`\n]*`")
EDIT_TOOLS = frozenset(("Edit", "Write", "NotebookEdit", "MultiEdit"))
BACKGROUND_TOOLS = frozenset(("Bash", "Agent", "Task"))
TASK_ID = re.compile(r"(?:with ID|Task ID|agentId):\s*([A-Za-z0-9_-]+)")
TASK_DONE = re.compile(r"<(?:task-id|tool-use-id)>([^<]+)</(?:task-id|tool-use-id)>")


def prose(text):
    """A message with fenced and inline code removed: rules judge what was said,
    not what was quoted."""
    return INLINE_CODE.sub("", FENCED_CODE.sub("", text or ""))


def records(path):
    """The main-thread records of the transcript tail, oldest first."""
    if not path or not os.path.exists(path):
        return []
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - TAIL_BYTES))
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and not record.get("isSidechain") \
                and record.get("type") in ("user", "assistant"):
            found.append(record)
    return found


def _content(record):
    return (record.get("message") or {}).get("content")


def _user_text(content):
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in (content or [])
                   if isinstance(b, dict) and b.get("type") == "text")


def is_human_turn(record):
    """True for a message the person typed. Tool results and system notices also
    arrive as "user" records; those do not start a new turn."""
    if record.get("type") != "user":
        return False
    said = _user_text(_content(record))
    return bool(said.strip()) and not said.lstrip().startswith("<")


class Step:
    """One thing Claude did: a text block or a tool call, with the call's result."""

    def __init__(self, kind, text="", name="", tool_input=None, tool_id=""):
        self.kind = kind            # "text" or "tool"
        self.text = text
        self.name = name
        self.input = tool_input or {}
        self.id = tool_id
        self.failed = False         # the tool result came back as an error
        self.turn = 0               # counts human messages seen before this step


def steps(path):
    """Every text block and tool call in the transcript tail, in order."""
    found, by_id, turn = [], {}, 0
    for record in records(path):
        content = _content(record)
        if record.get("type") == "user":
            if is_human_turn(record):
                turn += 1
            for block in (content if isinstance(content, list) else []):
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    step = by_id.get(block.get("tool_use_id"))
                    if step is not None and block.get("is_error"):
                        step.failed = True
            continue
        for block in (content if isinstance(content, list) else []):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and (block.get("text") or "").strip():
                step = Step("text", text=block["text"])
            elif block.get("type") == "tool_use":
                step = Step("tool", name=block.get("name") or "",
                            tool_input=block.get("input") if isinstance(block.get("input"), dict) else {},
                            tool_id=block.get("id") or "")
                by_id[step.id] = step
            else:
                continue
            step.turn = turn
            found.append(step)
    return found


def last_message(found):
    """The last text block Claude wrote, and the turn it belongs to."""
    for step in reversed(found):
        if step.kind == "text":
            return step.text, step.turn
    return "", 0


def background_work_pending(path):
    """True when work launched in the background has not reported back yet: a
    backgrounded Bash, Agent or Task call, or a Workflow. Such work wakes the
    session on its own, so a turn that ends while it runs is not a silent stop."""
    running, launched_this_turn = {}, False
    for record in records(path):
        content = _content(record)
        if record.get("type") == "user":
            said = _user_text(content)
            for block in (content if isinstance(content, list) else []):
                if isinstance(block, dict) and block.get("tool_use_id") in running:
                    result = block.get("content")
                    result = result if isinstance(result, str) else json.dumps(result)
                    task = TASK_ID.search(result or "")
                    if task:
                        running[block["tool_use_id"]] = task.group(1)
            if "<task-notification>" in said:
                for done in TASK_DONE.findall(said):
                    running = {k: v for k, v in running.items() if done not in (k, v)}
            if is_human_turn(record):
                launched_this_turn = False
            continue
        for block in (content if isinstance(content, list) else []):
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = block.get("name") or ""
            tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
            if name == "Workflow" or (name in BACKGROUND_TOOLS
                                      and tool_input.get("run_in_background") in (True, "true")):
                launched_this_turn = True
                running[block.get("id") or len(running)] = ""
            elif name == "TaskStop":
                stopped = tool_input.get("task_id") or tool_input.get("shell_id")
                running = {k: v for k, v in running.items() if v != stopped}
    return launched_this_turn or bool(running)
