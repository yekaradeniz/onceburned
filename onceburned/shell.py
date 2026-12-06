"""Just enough shell reading to tell a command from text that mentions one.

This is not a shell parser. It splits on separators outside quotes, drops
heredoc bodies, and finds the command word of a stage. Known gaps are listed
in the README; each one is a shape that has not caused a failure yet.
"""
import os
import re
import shlex

HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1.*?^\2\s*$", re.S | re.M)
# A heredoc fed to a shell is a script, not data, so its body is kept.
SHELL_HEREDOC = re.compile(
    r"(^|[\s;|&(])(bash|sh|zsh|ksh|dash)\s+[^\n;|&]*<<"
    r"|\|\s*(bash|sh|zsh|ksh|dash)\b"
)
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PREFIX_WORDS = frozenset(("sudo", "env", "nice", "nohup", "time", "command", "exec", "then",
                          "do", "else", "if", "elif", "while", "until", "!", "{", "("))
SHELLS = frozenset(("sh", "bash", "zsh", "ksh", "dash"))
STATEMENT_SEPARATORS = ("&&", "||", ";", "\n", "&")
STAGE_SEPARATORS = ("|&", "|")


def command_only(command):
    """The command with heredoc bodies removed, unless a shell runs the body."""
    if SHELL_HEREDOC.search(command):
        return command
    return HEREDOC.sub("<<BODY", command)


def split_outside_quotes(text, separators):
    """Split on any of `separators` that sits outside single and double quotes."""
    parts, start, index, quote = [], 0, 0, ""
    ordered = sorted(separators, key=len, reverse=True)
    while index < len(text):
        char = text[index]
        if quote:
            if char == "\\" and quote == '"':
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "'\"":
            quote = char
            index += 1
            continue
        if char == "\\":
            index += 2
            continue
        matched = next((sep for sep in ordered if text.startswith(sep, index)), None)
        # `2>&1` and `&>file` are redirects, not a background `&`
        if matched == "&" and (text[max(index - 1, 0):index] == ">"
                               or text[index + 1:index + 2] == ">"):
            matched = None
        if matched:
            parts.append(text[start:index])
            index += len(matched)
            start = index
        else:
            index += 1
    parts.append(text[start:])
    return [p for p in parts if p.strip()]


def statements(command):
    return split_outside_quotes(command, STATEMENT_SEPARATORS)


def stages(statement):
    return split_outside_quotes(statement, STAGE_SEPARATORS)


def words(text):
    try:
        return shlex.split(text, comments=False)
    except ValueError:
        return text.split()


def command_words(stage):
    """The words of a stage starting at its command word: env assignments and
    prefixes such as sudo are skipped. Empty when there is no command word."""
    found = words(stage)
    index = 0
    while index < len(found) and (ENV_ASSIGNMENT.match(found[index]) or found[index] in PREFIX_WORDS):
        index += 1
    return found[index:]


def shell_body(stage_words):
    """The script text of `bash -c "..."` style calls, or None."""
    if not stage_words or os.path.basename(stage_words[0]) not in SHELLS:
        return None
    for index, word in enumerate(stage_words[1:], 1):
        if word.startswith("-") and not word.startswith("--") and "c" in word[1:]:
            return stage_words[index + 1] if index + 1 < len(stage_words) else None
    return None


def each_stage(command, _depth=0):
    """Every pipeline stage of a command as a list of words, command word first,
    including the stages inside `bash -c "..."` up to three levels deep."""
    for statement in statements(command):
        for stage in stages(statement):
            found = command_words(stage)
            if not found:
                continue
            yield found
            if _depth < 3:
                body = shell_body(found)
                if body:
                    for inner in each_stage(body, _depth + 1):
                        yield inner


def git_calls(command):
    """(subcommand, args after it, all args, -C folder or None) for every git call."""
    for found in each_stage(command):
        if os.path.basename(found[0]) != "git":
            continue
        args, folder, index = found[1:], None, 0
        takes_value = {"-c", "-C", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
        while index < len(args):
            token = args[index]
            if token in takes_value:
                if token == "-C" and index + 1 < len(args):
                    folder = args[index + 1]
                index += 2
                continue
            if token.startswith("-"):
                index += 1
                continue
            yield token, args[index + 1:], args, folder
            break
