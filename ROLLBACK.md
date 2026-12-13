# Rollback to the published Godot pin

## 0. Purpose and authority

This document reverts the **unity-analysis worktree** to the accepted Godot project at:

```
a96cea23d5cf9f86cc5d301e0b6f87871cc9c324
```

It covers the migration-analysis deliverables produced with `MIGRATION_MATRIX.md` and any Unity-scaffolding files subsequently created in this worktree. It is a **workspace cleanup and verification procedure**, not an engine uninstall: no Unity editor, Hub or package was installed during the analysis (verified absent at the standard Windows paths; only `state/engines/godot-4.6.3` exists locally).

- **Do not commit.** No commit was made by this task. Commands below are local and reversible until the explicit destructive step.
- **Do not edit another worker's files or the integration database.** Kimi is the only integration authority (`AGENTS.md`).
- **Do not touch `D:`, proprietary content, DRM, other worktrees, `state/`, or `runs/`** except to preserve evidence as described in §3.
- The rollback is **fail-closed**: on any unexpected diff, missing pin, foreign process or ambiguous ownership, stop and escalate to Kimi rather than forcing a clean/reset.

Worktree path used throughout:

```powershell
$wt  = 'C:\Pratham\RE-1\agent-bootstrap\worktrees\unity-analysis'
$pin = 'a96cea23d5cf9f86cc5d301e0b6f87871cc9c324'
Set-Location $wt
```

---

## 1. What was actually created (rollback scope)

| Artifact | State at time of writing | Rollback action |
|---|---|---|
| `MIGRATION_MATRIX.md` | **Untracked** new file in this worktree | Remove explicitly (§5) |
| `ROLLBACK.md` | **Untracked** new file in this worktree | Remove last, after its instructions are archived (§5) |
| `Assets/`, `Packages/`, `ProjectSettings/`, `*.cs`, `*.asmdef`, `*.unity`, `*.meta`, `Library/`, `Temp/`, `Obj/`, `Builds/` | **Not created** by this analysis. Listed because a later Unity implementation may add them. | Remove only what `git status --short` / `git ls-files --others` actually shows (§5) |
| Godot source (`game/godot/**`), acceptance harness (`game/acceptance/**`), `phase_b_test_gate.py` | Tracked, **unmodified** by this analysis | Never delete or overwrite; verify byte-identical (§6) |
| Git LFS pointers (`*.avi`) | Tracked, **unmodified** | Never delete or rewrite pointers (§6) |
| Unity installation / Unity packages | **Never installed or downloaded** | Nothing to uninstall; do not install as part of rollback |

Because the analysis only wrote two Markdown files, the minimal rollback is: remove those two files, confirm HEAD is the pin, confirm a clean tree.

---

## 2. Preconditions (run before removing anything)

```powershell
Set-Location $wt

# 2.1 Confirm the worktree is the one in scope and is at the expected pin.
git rev-parse --show-toplevel
git rev-parse HEAD

# 2.2 See everything that exists locally, tracked and untracked.
git status --short
git log --oneline -3

# 2.3 Confirm no Unity process is running from this worktree.
Get-Process -Name Unity,UnityHub,UnityShaderCompiler,UnityCrashHandler64 -ErrorAction SilentlyContinue |
    Select-Object Id,ProcessName,Path
```

Stop. Do not continue if any of the following is true:

- `git rev-parse --show-toplevel` is not this `unity-analysis` path.
- A Unity process has an executable or working directory inside this worktree — terminate/reap **only owned** processes first; never signal a numeric PID blindly (`AGENTS.md`).
- `git status --short` shows modified **tracked** Godot files (` M game/godot/…`, ` M game/acceptance/…`). These may be another worker's changes: preserve and escalate; do not `git checkout` them away.
- HEAD is not the pin and the difference is not an obviously owned migration commit.

---

## 3. Preserve evidence before deletion

Per `AGENTS.md`: preserve session stdout/stderr, exit codes and evidence under `runs/<task>/`; never silently discard completed work.

```powershell
# 3.1 Create a task-local evidence directory (do not use /tmp or D:).
$task = 'UNITY-ANALYSIS-MIGRATION-MATRIX'
$evidence = Join-Path $wt ("runs/$task/rollback-" + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ'))
New-Item -ItemType Directory -Force $evidence | Out-Null

# 3.2 Archive the two deliverables before removing them from the worktree root.
Copy-Item (Join-Path $wt 'MIGRATION_MATRIX.md') $evidence -Force
Copy-Item (Join-Path $wt 'ROLLBACK.md') $evidence -Force

# 3.3 Archive current state snapshots.
git status --short            | Set-Content (Join-Path $evidence 'git-status.txt')
git rev-parse HEAD            | Set-Content (Join-Path $evidence 'head.txt')
git log --oneline -5          | Set-Content (Join-Path $evidence 'log.txt')
git lfs ls-files --all        | Set-Content (Join-Path $evidence 'lfs-files.txt')

# 3.4 If a later Unity implementation produced reports, copy only text/JSON evidence.
#     Never copy binaries, Library/ caches or generated build output into source.
```

The archived copies are the only record of the analysis after the worktree is cleaned. Keep them outside any integration commit.

---

## 4. Branch / commit safety (only if HEAD moved)

The analysis itself made **no commit**. If a later Unity implementation created commits in this worktree, preserve them before any destructive reset:

```powershell
# 4.1 Preserve the migration tip under a local backup branch (owner approval required).
git branch backup/unity-analysis-migration HEAD

# 4.2 Return the detached worktree to the published pin.
git checkout --detach $pin
```

Only if an owner explicitly authorizes discarding those commits:

```powershell
git reset --hard $pin
```

Never rewrite another worktree's branch, never force-push, and never use `git clean -fd` without the explicit pathspecs in §5.

---

## 5. Remove migration artifacts only

### 5.1 Minimal rollback (this analysis)

```powershell
Set-Location $wt
git clean -fd -- MIGRATION_MATRIX.md ROLLBACK.md
```

`git clean -fd -- <pathspec>` removes **untracked** files only and will not touch tracked Godot source. It is intentionally path-scoped: do not run a bare `git clean -fd` or `git clean -fdx`, which could delete another worker's untracked files or generated local state.

### 5.2 Full rollback (if a Unity scaffold was later added)

Enumerate first; remove only what is actually present and owned:

```powershell
# List every untracked file/dir so the removal set is explicit and reviewable.
git ls-files --others --exclude-standard
```

Then, for each path that genuinely exists from the Unity work:

```powershell
# Unity project scaffolding (untracked)
git clean -fd -- Assets Packages ProjectSettings

# Any loose C#/assembly definitions outside those folders — review the list, then remove by exact path.
# Example: git clean -fd -- Migration/PlayerCombat.cs Migration/Migration.asmdef

# Ignored Unity caches/build output: only with owner approval, and only these paths.
git clean -fdX -- Library Temp Obj Builds UserSettings Logs
```

Do **not** add `.runtime/`, `.godot/`, `build/`, `state/`, `runs/` or generated recordings to the cleanup pathspecs; they are local/generated and are not part of a source rollback.

If any Unity artifact is already **tracked** in this worktree (`.cs`, `.meta`, `manifest.json`, `ProjectSettings/*`), stop: that requires an integration-authority decision, not a local `git restore`, because it may have been committed by another worker.

### 5.3 LFS recordings

No rollback action required. If a reading session dereferenced them and you want the working copies restored:

```powershell
git lfs pull --include="*.avi"
```

Do not rewrite `.gitattributes` (`*.avi filter=lfs diff=lfs merge=lfs -text`) and do not convert the pointers into committed binaries.

---

## 6. Verification (run after removal)

All checks must pass before reporting completion.

```powershell
Set-Location $wt

# 6.1 HEAD is exactly the published pin.
$head = (git rev-parse HEAD).Trim()
if ($head -ne $pin) { throw "HEAD mismatch: $head" }

# 6.2 Working tree is clean (no untracked migration files, no tracked modifications).
$status = git status --short
if ($status) { throw "Working tree is not clean:`n$status" }

# 6.3 Godot source and acceptance harness are byte-identical to the pin.
git diff --exit-code HEAD -- game/godot game/acceptance
if ($LASTEXITCODE -ne 0) { throw 'Godot source changed; stop and escalate to Kimi' }

# 6.4 No Unity project artifacts remain.
Get-ChildItem -Force | Where-Object { $_.Name -in @('Assets','Packages','ProjectSettings','Library','Temp','Obj','Builds') } |
    Select-Object Name
Get-ChildItem -Recurse -File -Include *.cs,*.asmdef,*.unity,*.meta -ErrorAction SilentlyContinue |
    Select-Object FullName

# 6.5 LFS tracking is intact (two AVI pointers).
git lfs ls-files --all

# 6.6 No commit was created by this task.
git log --oneline -1    # expected: a96cea2 docs: refresh external execution audit
```

Optional narrow Godot checks — **do not run as part of this documentation task**, but run them if an owner asks for a post-rollback functional confirmation; they write to `game/.runtime/` and `runs/`, so treat their output as generated evidence, not source:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File game/godot/native.ps1 test
node --test game/tests/*.test.cjs
python -B phase_b_test_gate.py
python -B -m unittest discover -s game/acceptance/tests -v
```

Expected baselines (from `STATUS.md`): `Native route failures: 0`, `CHAR-001 controller failures: 0`, 147 Phase B tests. If the Godot runtime is unavailable, record it as a blocker rather than claiming a passed check.

---

## 7. Artifact → detection → removal → verification matrix

| Artifact | Detection | Removal | Verification |
|---|---|---|---|
| `MIGRATION_MATRIX.md` | `git status --short` → `?? MIGRATION_MATRIX.md` | `git clean -fd -- MIGRATION_MATRIX.md` | File absent; status clean |
| `ROLLBACK.md` | `?? ROLLBACK.md` | `git clean -fd -- ROLLBACK.md` (last) | File absent; status clean |
| `Assets/`, `Packages/`, `ProjectSettings/` | `git ls-files --others --exclude-standard` | `git clean -fd -- Assets Packages ProjectSettings` | No Unity project folders; no `.meta` |
| Loose `*.cs`, `*.asmdef`, `*.unity` | Same listing, review each path | `git clean -fd -- <exact paths>` | No matches in recursive file search |
| `Library/`, `Temp/`, `Obj/`, `Builds/` | `git status --ignored --short` | `git clean -fdX -- Library Temp Obj Builds` **only with owner approval** | Ignored Unity caches absent |
| Migration commits in this worktree | `git log --oneline -3` shows commits above the pin | Backup branch, then `git checkout --detach $pin`; `git reset --hard $pin` only with approval | `git rev-parse HEAD` equals pin |
| Modified tracked Godot files | `git diff --name-only HEAD -- game/godot game/acceptance` | **No automatic removal** — preserve and escalate | Diff empty or owner decision recorded |
| LFS AVI pointers | `git lfs ls-files --all` | None; optional `git lfs pull` | Pointer list unchanged (2 entries) |

---

## 8. Failure modes and escalation

| Symptom | Action |
|---|---|
| HEAD is a different commit with no backup | Stop. Recover the migration tip if still referenced; otherwise escalate to Kimi. Do not guess a reset target. |
| `git status --short` shows tracked modifications under `game/` | Stop. Snapshot them into `runs/<task>/`, identify the owner, and escalate. Do not `git checkout`/`git restore` another worker's work. |
| A Unity process still holds files in the worktree | Reap only the owned process using the harness's ownership checks; never `taskkill`/`kill` by bare PID. |
| `git clean` reports "permission denied" or skips a path | Record the exact path and error; do not force with `-f -f`. Escalate if it is tracked or foreign-owned. |
| `git lfs ls-files --all` is empty | Stop: LFS configuration may have been changed. Restore `.gitattributes` from the pin only after confirming no owner changes. |
| Godot checks fail after rollback | Record output and exit code under `runs/<task>/`; report as a blocker in `STATUS.md` **by the owner only**. This document does not claim a passed check. |
| Someone asks to "also roll back Unity" | There is no Unity installation to remove in this environment. Explain that no editor/packages were installed and refuse to install anything as a "rollback" step. |

---

## 9. Rollback acceptance criteria

- [ ] HEAD equals `a96cea23d5cf9f86cc5d301e0b6f87871cc9c324`.
- [ ] `git status --short` is empty (or contains only explicitly preserved evidence under `runs/`).
- [ ] `MIGRATION_MATRIX.md` and `ROLLBACK.md` archived under `runs/<task>/` and removed from the worktree root.
- [ ] No `Assets/`, `Packages/`, `ProjectSettings/`, `Library/`, `Temp/`, `Obj/`, `Builds/`, `.cs`, `.asmdef`, `.unity` or `.meta` files remain from this work.
- [ ] `git diff --exit-code HEAD -- game/godot game/acceptance` is empty.
- [ ] `git lfs ls-files --all` still lists the two AVI pointers; `.gitattributes` unchanged.
- [ ] No commit was created by this task; no other worktree, integration database, `state/`, `runs/` or `D:` was modified.
- [ ] Any blocked check is recorded with its output/exit code, not asserted as passing.

**Final statement:** the published Godot state is restored by removing untracked documentation and, if present, untracked Unity scaffolding — not by uninstalling software or rewriting tracked source. Report the outcome to Kimi for integration; do not stage or commit.
