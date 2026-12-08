# Agent workflow bootstrap

This is a standalone Python and SQLite experiment. The checked-in code has no package dependencies. It stores task contracts, dependencies and accepted JSON results. A human or supervising agent dispatches jobs through the provider CLIs, checks the exit code and outputs, and records accepted results.

Run from this directory in PowerShell.

```powershell
python queue_cli.py state/tasks.db ready
python queue_cli.py state/tasks.db status
python -m unittest discover -s tests -v
git worktree list
```

Use `add ID AGENT OBJECTIVE --after PREREQUISITE` to register work. Repeat `--after` for additional prerequisites. Use `record ID AGENT JSON` once the assigned agent's output passes the documented acceptance criteria. SQLite preserves the result across process restarts. The smoke tasks used synthetic inputs and verified separate provider sessions, dependency ordering and independent review.

There is manual dispatch and acceptance. Automatic provider adapters, retry and rate-limit handling, quota scheduling, worktree assignment, and build generation still need implementation. Git worktrees isolate working copies and are not security sandboxes. The initial database is machine-local and ignored by Git. The included registry records observed capabilities.
