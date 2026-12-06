# onceburned

Guard hooks for Claude Code, shipped as a plugin. Python 3.8+, standard library only.

## MAIN LAW: leave no temporary file or folder behind

This applies to every agent, every session and every subagent working in this repository. It comes before every other rule here.

1. Delete every file and folder you created once it will not be used again: temp files, `mkdtemp`, `/tmp`, `$TMPDIR`, scratchpad, worktrees, repo copies, trial output.
2. Before deleting, be sure nothing still needs it: no running process, no later step, not a deliverable, not tracked by git, not made by someone else. If one answer is "yes" or "not sure", do not delete. Delete only what you created.
3. Tests get a temp folder from `tests/helpers.py` and nowhere else. `GuardTest.tmp` is removed when the test ends, the process root at exit, and stale roots older than one hour on the next import. `tests/test_hygiene.py` fails if a test file skips `helpers` or opens its own temp folder.
4. Before you say a job is done, count your own files in the temp folder and the scratchpad. If something unused is left, the job is not done.
5. When you run a subagent, write this law into its brief, count while it runs, and check what it left.

## Test command

```bash
python3 -B -m unittest discover -s tests
```

`-B` keeps `__pycache__` out of the repository. A single file runs the same way and is covered by the same cleanup: `python3 -B tests/test_stop_rules.py`.

Measure leaks, do not assume them:

```bash
T=$(mktemp -d) && TMPDIR="$T/" python3 -B -m unittest discover -s tests; ls -A "$T"; rm -rf "$T"
```

The target is 0.

## Rules of the house

- A rule is one file in `onceburned/rules/`. Its docstring says what the failure cost ("The burn: ..."). A test enforces this.
- No rule ships for a mistake that has not happened. A new rule that has no replay data ships in `warn` mode.
- Every rule fails open. A guard must never be the reason a session stops working.
- A block message says what was stopped, why, and what to do instead. It never repeats a secret value.
- No dependencies. A hook that needs an install step is a hook that silently does not run.
- Credential prefixes never appear whole in source or tests: split the literal (`"gh" + "p_"`) or use a one-letter class (`pa[t]_`), so scanners do not flag this repository.
