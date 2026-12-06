<p align="center"><img src=".claude-plugin/icon.png" alt="onceburned" width="112"></p>

# onceburned

Guard hooks for Claude Code. Every rule was broken once.

<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.8%2B-brightgreen" alt="Python 3.8 or newer">
  <img src="https://img.shields.io/badge/dependencies-none-lightgrey" alt="No dependencies">
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-d97706" alt="Claude Code plugin">
</p>

A rule written in `CLAUDE.md` is a request. Claude follows it most of the time, and the one time it does not is the time that costs you. onceburned turns nine such rules into checks that run before a tool call or before a turn ends. A check does not forget.

Each rule in this repository comes from a real failure in real sessions. Each rule file opens with what that failure cost.

## What it looks like

Claude tries to stage everything. The call is refused, and Claude is told what to do instead:

```text
BLOCKED by onceburned [git-blanket]: `git add -A` stages files nobody looked at,
credential files included. Run `git status --short`, then stage each path by name.
```

Claude ran the tests, edited a file, then wrote "All tests pass." You see this note:

```text
onceburned [unproven-done] warning: the last message states a result the session does not back up:
  - "All tests pass.": dates.py was edited after the last test run, so that result is stale.
Run the check now and report what it printed, or say plainly that it was not run.
```

Both are the tool's real output, copied from a run of the installed plugin.

## The rules

| Rule | Stops | Default |
|---|---|---|
| `secret-print` | `cat .env` and any other command or file read that prints a credential file | block |
| `staged-secret` | a `git commit` whose staged diff holds a credential value | block |
| `git-blanket` | `git add -A`, `git add .`, `git add -f`, `git push --force` | block |
| `same-call-commit` | staging and committing in one command, which hides the diff from `staged-secret` | block |
| `wait-loop` | a background `while ... sleep` loop with no time limit | block |
| `inplace-edit` | `sed -i` and `perl -i`, which change files with no diff and no undo | block |
| `promise-stop` | a turn that ends on "I'm continuing now" with nothing running | block |
| `unproven-done` | "all tests pass" with no test run after the last edit | warn |
| escalation | a warning shown 3 times in one session and ignored becomes a block | mode |

## What each rule cost

**`secret-print`.** Printing a credential file copies every secret in it into the session transcript. Transcripts are plain text on disk and nothing sweeps them. One audit found 520 copies of a single OAuth refresh token in 104 transcript files. Rotating the key removed none of them.

**`git-blanket`.** `git add -A` stages files nobody looked at. In one repository that put 976 files and several live tokens into one commit. A force push overwrites commits already on the server, including the ones an automation pushed that morning.

**`wait-loop`.** A background command never times out. A loop written to "wait for the judges" ran for 21 hours because its condition never came true. In one month of sessions, 76 of 424 background shell calls were wait loops with no limit.

**`inplace-edit`.** A shell edit shows no diff and changes nothing without saying so when its pattern does not match. In four days it broke work nine times: a pattern recalled from memory that was not in the file, a multi-file script that stopped halfway, a README rewrite that dropped a required disclosure. A replay of 44,000 past shell commands found 275 such edits.

**`promise-stop`.** Claude writes "continuing with the rest" and the turn ends with nothing running. The person waits, then asks "what is the status?". A replay of 93 turns found 14 that ended on a promise phrase. 8 were honest: work was running, or the next move was the person's. 6 were silent stops. The rule flags those 6 and none of the 8.

**`staged-secret` and `same-call-commit`.** A secret in git history is public once the branch is pushed. `staged-secret` reads the staged diff before the commit runs. A hook runs before its command, so `git add x && git commit` has no staged diff to read at that moment. `same-call-commit` closes that gap.

**Escalation.** A note about leftover temp folders fired 47 times in four days and was never acted on. A warning nobody reads protects nothing. In `escalate` mode a rule warns twice and blocks the third time, then at most once per hour.

## `unproven-done`

"All tests pass." is the cheapest sentence to write and the most expensive to believe. This rule reads the session and checks the sentence against what ran. It objects in three cases:

1. The message says a check passed, and no such check ran in the session.
2. The check ran, and a code or config file was edited after it. The result is stale.
3. The last run of that check came back as an error.

It covers four kinds of claim: tests, build, lint and type check. It reads English and Turkish.

This rule is new in onceburned, so it ships in warn mode: you see a note, nothing is blocked. Before release it was replayed over 400 real session transcripts with 2,085 turn endings. It found 40 claims and flagged 8. In 6 of the 8 a code or config file had been edited after the last test run. 2 were false alarms: the session had run its own check scripts, which the rule did not recognize as test commands.

Plans, conditions and questions are not claims: "once the tests pass", "make sure the build succeeds", "do the tests pass?" all pass through. So does "this test passes a null value to the parser".

## Install

You need Claude Code and `python3` (3.8 or newer). Nothing else is installed.

```bash
claude plugin marketplace add yekaradeniz/onceburned
```

```bash
claude plugin install onceburned@onceburned
```

Both commands were run against this repository on 2026-12-07. Claude Code reported 2 hooks, PreToolUse and Stop, at a cost of 0 context tokens.

Start a new session. To check it works, ask Claude to run `git add -A` in a scratch repository. The call is refused with a message that starts `BLOCKED by onceburned [git-blanket]`.

If `python3` is missing, the hooks do nothing and your session runs as before.

## Configure

Create `.claude/onceburned.json` in a project, or `~/.claude/onceburned.json` for every project. The project file wins.

```json
{
  "rules": {
    "unproven-done": "escalate",
    "inplace-edit": "warn",
    "wait-loop": "off"
  }
}
```

| Mode | What happens |
|---|---|
| `block` | The tool call is refused, or the turn is not allowed to end. Claude is told why and what to do instead. |
| `escalate` | A warning the first two times in a session. A block the third time, then at most once per hour. |
| `warn` | You see a note. Nothing is blocked. |
| `off` | The rule does not run. |

A mistyped rule name or mode is ignored and the default stays. A typo never switches a guard off.

## What it is not

onceburned stops accidents. It is not a sandbox. A session that wants to print a secret can find a command this tool does not read. The known gaps:

- `secret-print` knows credential files by name (`.env`, `.netrc`, `id_rsa`, `*.pem`, `secrets/`). A secret in a file with another name is not seen. It does not stop `env` or `echo $TOKEN`.
- `inplace-edit` does not see `find -exec sed -i`, `xargs sed -i` or `ruby -pi`.
- `git-blanket` does not see a force push written as a `+` refspec (`git push origin +main`).
- `staged-secret` knows 12 credential shapes. A secret with another shape is not seen.
- `promise-stop` and `unproven-done` read English and Turkish only.
- The two message rules read the session transcript, whose format Claude Code does not document. If the format changes, they go quiet. They do not block by mistake.

Every rule fails open. A bug in onceburned lets the call through and writes one line to the log.

## The log

Every warning and block is one line in `~/.claude/onceburned/log.jsonl`: the time, the rule, and whether it warned or blocked. Count how often a rule fired:

```bash
cut -d'"' -f8 ~/.claude/onceburned/log.jsonl | sort | uniq -c
```

The log is capped at 1 MB. Per-session counters older than 2 days are deleted.

## Write your own rule

A rule is one Python file in `onceburned/rules/`:

```python
"""no-prod-db: no command that names the production database.

The burn: say what happened, with a number if you have one.
"""
from ..core import Finding

ID = "no-prod-db"
EVENT = "PreToolUse"
TOOLS = ("Bash",)
DEFAULT_MODE = "block"


def check(ctx):
    if "prod-db.internal" in ctx.command:
        return Finding("this command names the production database. Use the replica.")
    return None
```

Import it in `onceburned/rules/__init__.py` and add it to `ALL_RULES`. A test fails if a rule file does not say what it cost.

## What burned you?

Every rule here started as one bad afternoon. If Claude Code cost you one, [open an issue](https://github.com/yekaradeniz/onceburned/issues/new?template=burn.md) and say what happened: the command or the message, and what it cost. A burn with a clear shape becomes a rule.

## Test

```bash
python3 -B -m unittest discover -s tests
```

57 tests, under one second, standard library only. The suite runs on Python 3.9 and 3.14. It leaves no file behind: measured at 0 leftovers for the full run, a single file and a single test, and a run killed by a signal is cleaned up by the next one.

## License

MIT. See [LICENSE](LICENSE).

Built by [Yunus Emre Karadeniz](https://github.com/yekaradeniz).
