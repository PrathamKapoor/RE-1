"""Reconstruct the external execution ledger from local CLI, SQLite and Git evidence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.execution_ledger import make_usage_event, parse_agy_log, parse_codex_log, parse_opencode_log

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"

CODEX = {"runtime": "codex", "provider": "ChatGPT/Codex", "model": "gpt-6.2-sol"}
GEMINI = {"runtime": "gemini", "provider": "Google Antigravity", "model": "gemini-4-hydrogen-high"}
FLASH = {"runtime": "flash", "provider": "OpenCode Zen", "model": "opencode/hy4-flash-free"}
NEMOTRON = {"runtime": "nemotron", "provider": "OpenRouter", "model": "openrouter/nvidia/nemotron-3.5-super-vl:free"}
NEMOTRON_ZEN = {"runtime": "nemotron", "provider": "OpenCode Zen", "model": "opencode/nemotron-3.5-super-vl-free"}

INTEGRATION_COMMITS = {
    "ENGINE-CTRL": "d24539415e9a5e1fa2703c1ef7136101c5752298",
    "CTRL-NATIVE": "d24539415e9a5e1fa2703c1ef7136101c5752298",
    "CTRL-REFINE-1": "d24539415e9a5e1fa2703c1ef7136101c5752298",
    "RECON-001": "47e537a44a4d238f432dae7af2ea81af8a0f091c",
    "VISQA-001": "1fa23e6f3cdf35fd8b3f69740eac9bc96b139506",
    "VISQA-REFINE-1": "1fa23e6f3cdf35fd8b3f69740eac9bc96b139506",
    "VISQA-REFINE-2": "1fa23e6f3cdf35fd8b3f69740eac9bc96b139506",
    "ENV-001": "46b5107b46245e6681ab26d30c2495038c585217",
    "RECON-VISUAL-001": "afedd23bf64ae8fed33eb618d758650471b80066",
    "PROG-001": "d13d1ee143fb487de3503618f49c6c551c79e773",
    "UNIFY-001": "29f1aa1863ca49db72de1eb8376f9dbda78e5cc8",
    "PACKFIX-001": "ae6e7cbc43034869f987c5481596142ebc9ec356",
    "PACKFIX-VERIFY": "ae6e7cbc43034869f987c5481596142ebc9ec356",
    "INPUT-PAUSE-001": "ae6e7cbc43034869f987c5481596142ebc9ec356",
}

DIRECT_TASK_IDS = {"ASSET-001", "BUILD-001", "CTRL-REVIEW", "VISQA-REVIEW", "VISQA-REVIEW-2", "VISQA-REVIEW-3"}


def spec(task_id, route, worktree, log, exit_code, duration, *, result=None, verification=None,
         attempt_id="main", provider_pid=None, integration_commit=None):
    return {
        "task_id": task_id, "attempt_id": attempt_id, **route, "worktree": worktree,
        "log": log, "exit_code": exit_code, "background_duration": duration,
        "result": result, "verification": verification or {"status": "unverified"},
        "provider_pid": provider_pid,
        "integration_commit": INTEGRATION_COMMITS.get(task_id, integration_commit),
    }


SPECS = [
    spec("ORCH-001", FLASH, "worktrees/flash", "runs/ORCH-001/session.jsonl", "runs/ORCH-001/exit_code.txt", 541.82,
         result="worktrees/flash/result.json", verification={"status": "changes_required", "evidence": "19 tests passed independently; Codex review found 12 findings"}),
    spec("ENGINE-CTRL", CODEX, "worktrees/codex", "runs/ENGINE-CTRL/session.jsonl", "runs/ENGINE-CTRL/exit_code.txt", 886.99,
         result="worktrees/codex/CTRL-001.result.json", verification={"status": "partial", "evidence": "15 browser tests and live Chromium input passed; no native executable in first pass"}),
    spec("RECON-001", GEMINI, "worktrees/gemini", "runs/RECON-001/session.json", "runs/RECON-001/exit_code.txt", 2.13,
         attempt_id="attempt1", verification={"status": "failed", "evidence": "Antigravity argument parse error before model execution"}),
    spec("RECON-001", GEMINI, "worktrees/gemini", "runs/RECON-001/session-attempt2.json", "runs/RECON-001/exit_code-attempt2.txt", 14.59,
         attempt_id="attempt2", verification={"status": "failed", "evidence": "Headless read_file permission denied; no implementation result"}),
    spec("RECON-001", GEMINI, "worktrees/gemini", "runs/RECON-001/session-attempt3.json", "runs/RECON-001/exit_code-attempt3.txt", 859.53,
         result="worktrees/gemini/result.json", attempt_id="attempt3", verification={"status": "passed_with_limits", "evidence": "15 reconstruction tests passed independently; Blender blocked"}),
    spec("VISQA-001", NEMOTRON, "worktrees/nemotron", "runs/VISQA-001/session.jsonl", "runs/VISQA-001/exit_code.txt", 778.34,
         attempt_id="initial", verification={"status": "failed", "evidence": "OpenRouter free daily quota exhausted after partial implementation"}),
    spec("VISQA-001", NEMOTRON_ZEN, "worktrees/nemotron", "runs/VISQA-001/session-recovery.jsonl", "runs/VISQA-001/exit_code-recovery.txt", 1099.82,
         result="worktrees/nemotron/result.json", attempt_id="recovery", verification={"status": "passed_after_refinement", "evidence": "Initial 25 tests passed; final 48 tests and independent review passed after Codex refinements"}),
    spec("ORCH-REVIEW", CODEX, "worktrees/flash", "runs/ORCH-REVIEW/session.jsonl", "runs/ORCH-REVIEW/exit_code.txt", 181.61,
         result="runs/ORCH-REVIEW/final.md", verification={"status": "changes_required", "evidence": "Codex reproduced 12 orchestration defects"}),
    spec("ORCH-REFINE-1", FLASH, "worktrees/flash", "runs/ORCH-REFINE-1/session.jsonl", "runs/ORCH-REFINE-1/exit_code.txt", 909.24,
         verification={"status": "changes_required", "evidence": "46 tests passed independently; second Codex review found further defects; Zen quota interrupted result writing"}),
    spec("ORCH-REVIEW-2", CODEX, "worktrees/flash", "runs/ORCH-REVIEW-2/session.jsonl", "runs/ORCH-REVIEW-2/exit_code.txt", 345.81,
         result="runs/ORCH-REVIEW-2/final.md", verification={"status": "changes_required", "evidence": "Second review reproduced 12 findings"}),
    spec("CTRL-NATIVE", CODEX, "worktrees/codex", "runs/CTRL-NATIVE/session.jsonl", "runs/CTRL-NATIVE/exit_code.txt", 731.96,
         result="worktrees/codex/CTRL-NATIVE.result.json", verification={"status": "blocked_export", "evidence": "22 headless and 22 rendered checks passed; unsigned export blocked by Application Control"}),
    spec("RECON-REVIEW", NEMOTRON_ZEN, "worktrees/gemini", "runs/RECON-REVIEW/session.jsonl", "runs/RECON-REVIEW/exit_code.txt", 47.84,
         verification={"status": "refused", "evidence": "Provider content-safety rejection after synthetic image input; no visual verdict"}),
    spec("CTRL-REFINE-1", CODEX, "worktrees/codex", "runs/CTRL-REFINE-1/session.jsonl", "runs/CTRL-REFINE-1/exit_code.txt", 249.39,
         result="worktrees/codex/CTRL-REFINE-1.result.json", verification={"status": "passed", "evidence": "26 native and 15 browser checks passed; rendered and physical-input acceptance passed"}),
    spec("ORCH-REFINE-2", GEMINI, "worktrees/flash", "runs/ORCH-REFINE-2/session.json", "runs/ORCH-REFINE-2/exit_code.txt", 14245.39,
         result="worktrees/flash/refinement-2.result.json", verification={"status": "changes_required", "evidence": "61 tests passed independently; third review found 10 further findings; owned hung test tree stopped"}),
    spec("VISQA-REFINE-1", CODEX, "worktrees/nemotron", "runs/VISQA-REFINE-1/session.jsonl", "runs/VISQA-REFINE-1/exit_code.txt", 528.12,
         result="worktrees/nemotron/VISQA-REFINE-1.result.json", verification={"status": "changes_required", "evidence": "44 tests passed; second review found two remaining edge cases"}),
    spec("VISQA-REFINE-2", CODEX, "worktrees/nemotron", "runs/VISQA-REFINE-2/session.jsonl", "runs/VISQA-REFINE-2/exit_code.txt", 218.84,
         result="worktrees/nemotron/VISQA-REFINE-2.result.json", verification={"status": "passed", "evidence": "48 tests and final independent review passed"}),
    spec("ENV-001", CODEX, "worktrees/environment", "runs/ENV-001/session.jsonl", "runs/ENV-001/exit_code.txt", 503.12,
         result="worktrees/environment/ENV-001.result.json", verification={"status": "passed_physics_visual_open", "evidence": "14 headless and 20 rendered checks passed independently"}),
    spec("PROG-001", CODEX, "worktrees/progression", "runs/PROG-001/session.jsonl", "runs/PROG-001/exit_code.txt", 631.50,
         result="worktrees/progression/PROG-001.result.json", verification={"status": "passed", "evidence": "55 headless/persistence checks and 20 rendered checks passed"}),
    spec("UNIFY-001", CODEX, "worktrees/unify", "runs/UNIFY-001/session.jsonl", "runs/UNIFY-001/exit_code.txt", 525.00,
         result="worktrees/unify/UNIFY-001.result.json", verification={"status": "passed", "evidence": "81 legacy and 22 integrated checks passed with fresh-process restart"}),
    spec("ORCH-REFINE-3", GEMINI, "worktrees/flash", "runs/ORCH-REFINE-3/session.json", "runs/ORCH-REFINE-3/exit_code.txt", 558.64,
         result="worktrees/flash/refinement-3.result.json", verification={"status": "changes_required", "evidence": "72 tests passed independently; fourth review found 10 remaining findings"}),
    spec("ORCH-REVIEW-3", CODEX, "worktrees/flash", "runs/ORCH-REVIEW-3/session.jsonl", "runs/ORCH-REVIEW-3/exit_code.txt", 248.75,
         result="runs/ORCH-REVIEW-3/final.md", verification={"status": "changes_required", "evidence": "Third review reproduced 10 findings"}),
    spec("ORCH-REVIEW-4", CODEX, "worktrees/flash", "runs/ORCH-REVIEW-4/session.jsonl", "runs/ORCH-REVIEW-4/exit_code.txt", 220.88,
         result="runs/ORCH-REVIEW-4/final.md", verification={"status": "changes_required", "evidence": "Fourth review reproduced 10 findings; experimental dispatcher not integrated"}),
    spec("DISPATCH-SMOKE", CODEX, "worktrees/codex", None, "runs/DISPATCH-SMOKE/exit_code.txt", 5.70,
         result="runs/DISPATCH-SMOKE/tasks.db", verification={"status": "passed", "evidence": "Real dispatcher attempt accepted answer 42 with acceptance exit 0"}),
    spec("RECON-REVIEW-2", NEMOTRON_ZEN, "worktrees/environment", "runs/RECON-REVIEW-2/session.jsonl", "runs/RECON-REVIEW-2/exit_code.txt", 5.60,
         verification={"status": "quota_blocked", "evidence": "OpenCode Zen free usage quota error before review"}),
    spec("RECON-VISUAL-001", GEMINI, "worktrees/gemini", "runs/RECON-VISUAL-001/session.json", "runs/RECON-VISUAL-001/exit_code.txt", 1475.21,
         result="worktrees/gemini/RECON-VISUAL-001.result.json", verification={"status": "passed_with_limits", "evidence": "17 reconstruction and 14/20 adapter checks passed; independent Nemotron verdict unavailable"}),
    spec("PACKFIX-001", CODEX, "worktrees/packfix", "runs/PACKFIX-001/session.jsonl", "runs/PACKFIX-001/exit_code.txt", 369.56,
         result="worktrees/packfix/PACKFIX-001.result.json", verification={"status": "blocked", "evidence": "Root cause unconfirmed; desktop launch approval failed before NoCapture comparison"}),
    spec("PACKFIX-REVIEW", GEMINI, ".", "runs/PACKFIX-REVIEW/session.json", "runs/PACKFIX-REVIEW/exit_code.txt", 462.66,
         verification={"status": "completed_read_only", "evidence": "Independent root-cause investigation completed without edits"}),
    spec("RESOURCE-001", CODEX, "worktrees/resources", "runs/RESOURCE-001/session.jsonl", "runs/RESOURCE-001/exit_code.txt", 442.30,
         result="worktrees/resources/RESOURCE-001.result.json", verification={"status": "ready_for_review", "evidence": "Codex reports scheduler and Hexsembly specification ready for Kimi review"}),
    spec("AUDIT-GEMINI", GEMINI, ".", "runs/AUDIT-GEMINI/session.json", "runs/AUDIT-GEMINI/exit_code.txt", 543.04,
         verification={"status": "completed_read_only", "evidence": "Independent Antigravity/OpenCode execution audit completed"}),
]


def read_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None


def exit_code(path: Path):
    if not path.exists():
        return None
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def mtime(path: Path):
    if not path.exists():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def iso(value: datetime | None):
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z") if value else None


def result_files(result) -> list[dict]:
    if not isinstance(result, dict):
        return []
    files = result.get("files", [])
    if isinstance(files, dict):
        files = files.get("tracked", [])
    output = []
    if isinstance(files, list):
        for item in files:
            path = item if isinstance(item, str) else item.get("path") if isinstance(item, dict) else None
            if isinstance(path, str):
                output.append({"path": path, "change": "created_or_modified", "evidence": "result_manifest"})
    return output


def dispatch_record(spec, root: Path) -> dict:
    database = sqlite3.connect(f"file:{(root / spec['result']).as_posix()}?mode=ro", uri=True)
    try:
        database.row_factory = sqlite3.Row
        attempt = database.execute("SELECT * FROM attempt ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        database.close()
    stdout = attempt["stdout"] or ""
    temporary = root / "runs/DISPATCH-SMOKE/provider-stdout.jsonl"
    if not temporary.exists():
        temporary.write_text(stdout, encoding="utf-8")
    parsed = parse_codex_log(temporary)
    started = datetime.fromtimestamp(attempt["started_at"], timezone.utc)
    ended = datetime.fromtimestamp(attempt["finished_at"], timezone.utc)
    return {
        "provider_request_id": attempt["session_reference"],
        "process_id": attempt["pid"],
        "started_at": iso(started), "ended_at": iso(ended),
        "duration_seconds": attempt["duration"],
        "duration_evidence": "sqlite_attempt_timestamps",
        "exit_code": attempt["exit_code"],
        "token_usage": parsed["token_usage"], "token_usage_scope": parsed["token_usage_scope"],
        "result_files": [],
        "worker_result": json.loads(attempt["result"]) if attempt["result"] else None,
    }


def build_record(specification: dict, root: Path) -> dict:
    log = root / specification["log"] if specification.get("log") else None
    exit_path = root / specification["exit_code"]
    result_path = root / specification["result"] if specification.get("result") else None
    runtime = specification["runtime"]
    parsed = None
    if specification["task_id"] == "DISPATCH-SMOKE":
        parsed = dispatch_record(specification, root)
    else:
        if runtime == "codex":
            parsed = parse_codex_log(log)
        elif runtime == "gemini":
            parsed = parse_agy_log(log)
        else:
            parsed = parse_opencode_log(log)
        ended = mtime(exit_path) or mtime(log)
        duration = parsed.get("duration_seconds")
        if duration is None:
            duration = specification.get("background_duration")
        started = None
        if parsed.get("started_at"):
            started = parsed["started_at"]
        elif ended is not None and duration is not None:
            started = iso(ended - timedelta(seconds=duration))
        parsed.update({
            "provider_request_id": parsed.get("provider_request_id"),
            "process_id": specification.get("provider_pid"),
            "started_at": started, "ended_at": parsed.get("ended_at") or iso(ended),
            "duration_seconds": duration,
            "duration_evidence": "cli_duration" if parsed.get("duration_seconds") is not None else "background_notice_and_exit_mtime" if duration is not None else "unavailable",
            "exit_code": exit_code(exit_path),
        })
    result = read_json(result_path) if result_path and result_path.suffix == ".json" else None
    files = result_files(result)
    if not files and runtime in {"flash", "nemotron"}:
        files = [{"path": path, "change": "created_or_modified", "evidence": "session_tool_path"}
                 for path in dict.fromkeys(parsed.get("tool_paths", []))]
    code = parsed["exit_code"]
    record = {
        "event": "external_execution",
        "execution_kind": "verified_external_agent_invocation",
        "task_id": specification["task_id"], "attempt_id": specification["attempt_id"],
        "invocation_id": f"{specification['task_id']}-{specification['attempt_id']}",
        "runtime": runtime, "provider": specification["provider"], "model": specification["model"],
        "worktree": specification["worktree"],
        "started_at": parsed["started_at"], "ended_at": parsed["ended_at"],
        "duration_seconds": parsed["duration_seconds"],
        "duration_evidence": parsed["duration_evidence"],
        "process_id": parsed["process_id"],
        "provider_request_id": parsed["provider_request_id"],
        "token_usage": parsed["token_usage"], "token_usage_scope": parsed["token_usage_scope"],
        "exit_code": code, "status": "completed" if code == 0 else "failed" if code is not None else "unknown",
        "error": parsed.get("session_error"),
        "files": files, "worker_git_commits": [],
        "integration_commit": specification.get("integration_commit"),
        "verification": specification.get("verification", {"status": "unverified"}),
        "evidence": {"log": specification["log"], "exit_code_file": specification["exit_code"],
                     "result_manifest": specification.get("result")},
    }
    if result and result.get("status") is not None:
        record["worker_reported_status"] = result["status"]
    return record


def uninvoked_tasks(queue_rows, records, direct_task_ids=None):
    invoked = {record["task_id"] for record in records}
    direct = set(direct_task_ids or ())
    return sorted(row["id"] for row in queue_rows if row["result"] is None and row["id"] not in invoked and row["id"] not in direct)


def internal_agents():
    return [
        {"event": "orchestrator_internal_agent", "agent": "AssetInteropScout", "runtime": "OMP internal subagent",
         "provider": "NVIDIA", "model": "nvidia/moonshotai/kimi-k3.1-pro:high", "duration_seconds": 4140,
         "status": "completed", "evidence": "agent://AssetInteropScout", "not_external_runtime": True},
        {"event": "orchestrator_internal_agent", "agent": "VisualQaReview", "runtime": "OMP internal subagent",
         "provider": "NVIDIA", "model": "nvidia/moonshotai/kimi-k3.1-pro:max", "duration_seconds": 3960,
         "status": "passed", "evidence": "agent://VisualQaReview", "not_external_runtime": True},
        {"event": "orchestrator_internal_agent", "agent": "NativeGameplayReview", "runtime": "OMP internal subagent",
         "provider": "NVIDIA", "model": "nvidia/moonshotai/kimi-k3.1-pro:max", "duration_seconds": 1261,
         "status": "failed_rate_limit", "evidence": "agent://NativeGameplayReview", "not_external_runtime": True},
    ]


def git_actions():
    output = subprocess.check_output(["git", "-C", str(ROOT), "log", "--format=%H|%cI|%s", "--reverse"], text=True)
    actions = []
    for line in output.splitlines():
        commit, timestamp, subject = line.split("|", 2)
        source_tasks = [task for task, integration in INTEGRATION_COMMITS.items() if commit.startswith(integration[:12])]
        actions.append({"event": "orchestrator_action", "kind": "integration_commit", "commit": commit,
                        "timestamp": timestamp, "subject": subject, "source_tasks": source_tasks,
                        "actor": "Kimi integration authority"})
    return actions


def resource_telemetry():
    observations = [{
        "event": "quota_observation", "provider": "Google Antigravity", "confidence": "verified",
        "source": "state/resources/agy-usage.txt",
        "weekly_limit_remaining_percent": 77, "weekly_reset_at": "2026-12-13T15:13:34Z",
        "five_hour_limit_remaining_percent": 50, "five_hour_reset_at": "2026-12-09T05:05:04Z",
    }, {
        "event": "quota_observation", "provider": "NVIDIA", "confidence": "unavailable",
        "source": "state/resources/omp-usage.json", "reason": "No account usage report, reset or pricing telemetry",
    }, {
        "event": "quota_observation", "provider": "OpenCode", "confidence": "verified_historical_usage_only",
        "source": "state/resources/opencode-stats.txt", "remaining_allowance": None, "reset_at": None,
        "note": "Aggregate historical usage only; not a remaining-quota measurement",
    }]
    return observations


def write_json(path: Path, value) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def preserved_forward_events(path: Path, historical_invocation_ids: set[str]) -> list[dict]:
    if not path.exists():
        return []
    preserved = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        event_type = event.get("event")
        if event_type in {"orchestrator_internal_agent", "orchestrator_action", "resource_observation", "quota_observation"}:
            continue
        if event_type in {"external_execution", "execution_started", "execution_finished", "execution_completed"} \
                and event.get("invocation_id") in historical_invocation_ids:
            continue
        preserved.append(event)
    return preserved


def raw_forward_events(forward: list[dict], records: list[dict]) -> list[dict]:
    normalized = {record["invocation_id"] for record in records}
    return [event for event in forward if not (
        event.get("event") in {"execution_finished", "execution_completed"}
        and event.get("invocation_id") in normalized
    )]


def apply_file_attributions(records: list[dict], forward: list[dict]) -> None:
    for record in records:
        paths = {item.get("path") for item in record.get("files", [])}
        for event in forward:
            if event.get("event") != "file_attribution" or event.get("invocation_id") != record["invocation_id"]:
                continue
            for item in event.get("files", []):
                if item.get("path") not in paths:
                    record.setdefault("files", []).append(item)
                    paths.add(item.get("path"))


def apply_verifications(records: list[dict], forward: list[dict]) -> None:
    latest = {event["invocation_id"]: event for event in forward
              if event.get("event") == "verification" and event.get("invocation_id")}
    fields = ("status", "reviewer", "evidence", "tests", "occurred_at",
              "resolution_task", "addresses_invocation")
    for record in records:
        event = latest.get(record["invocation_id"])
        if event:
            record["verification"] = {key: event[key] for key in fields if key in event}


def main() -> None:
    records = [build_record(item, ROOT) for item in SPECS]
    with sqlite3.connect(ROOT / "state/tasks.db") as database:
        database.row_factory = sqlite3.Row
        queue = [dict(row) for row in database.execute("SELECT id,result FROM task")]
    actions = git_actions()
    resources = resource_telemetry()
    ledger = ROOT / "state/execution-ledger.jsonl"
    forward = preserved_forward_events(ledger, {record["invocation_id"] for record in records})
    for event in forward:
        if event.get("event") == "execution_finished":
            event.setdefault("verification", {"status": "unverified", "evidence": "Process completion is not task acceptance"})
            integration = INTEGRATION_COMMITS.get(event.get("task_id"))
            if integration:
                event.setdefault("integration_commit", integration)
            records.append(event)
    apply_verifications(records, forward)
    apply_file_attributions(records, forward)
    pending = uninvoked_tasks(queue, records, DIRECT_TASK_IDS)
    generated = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    audit = {
        "schema_version": 1, "generated_at": generated,
        "summary": {
            "verified_external_invocations": len(records),
            "completed_external_invocations": sum(r["status"] == "completed" for r in records),
            "failed_external_invocations": sum(r["status"] == "failed" for r in records),
            "orchestrator_internal_agents": 3,
            "orchestrator_integration_commits": len(actions),
            "planned_uninvoked_task_ids": pending,
            "simulated_external_agents": 0,
        },
        "external_executions": records,
        "orchestrator_internal_agents": internal_agents(),
        "orchestrator_actions": actions,
        "resource_observations": resources,
        "resource_allocations": [event for event in forward if event.get("event") == "resource_allocation"],
        "independent_cross_checks": {
            "gemini_antigravity_opencode_audit": "runs/AUDIT-GEMINI/session.json",
            "real_dispatch_sqlite": "runs/DISPATCH-SMOKE/tasks.db",
            "migration_comparison": "runs/ORCH-MIGRATION/{original,migrated}.json",
        },
        "limitations": [
            "OS process IDs are null where no process-history evidence exists; provider session IDs are not relabeled as PIDs.",
            "Codex start times use exit-file mtime minus observed background duration; OpenCode uses event timestamps; Antigravity uses CLI duration and exit metadata.",
            "Result manifests and explicit session tool paths provide file attribution; cumulative worktree changes are not assigned to the wrong attempt.",
            "Worker edits are distinguished from later Kimi integration commits; no worker Git commits were found in the reviewed worktrees.",
            "Historical 429 responses are not current quota telemetry. Pricing and unavailable allowance/reset fields remain null.",
        ],
    }
    write_json(ROOT / "EXECUTION_AUDIT.json", audit)
    ledger = ROOT / "state/execution-ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.write(json.dumps(make_usage_event(record), ensure_ascii=False, separators=(",", ":")) + "\n")
        for record in internal_agents():
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        for record in actions:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        for record in resources:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        for record in raw_forward_events(forward, records):
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    summary = [
        "# Execution audit", "",
        f"- Verified external invocations: **{len(records)}**",
        f"- Completed external processes: **{audit['summary']['completed_external_invocations']}**",
        f"- Failed external processes: **{audit['summary']['failed_external_invocations']}**",
        "- OMP-internal subagents: **3** (not counted as external coding runtimes)",
        f"- Kimi integration commits: **{len(actions)}**",
        f"- Planned but uninvoked task IDs: **{', '.join(pending) if pending else 'none'}**",
        "- Simulated external agents: **0**", "",
        "Canonical records: `EXECUTION_AUDIT.json` and `state/execution-ledger.jsonl`.",
        "Provider session IDs, not OS PIDs, are used unless actual process evidence exists. Missing values remain null.",
        "Resource observations distinguish verified allowances, historical usage and unavailable telemetry.",
    ]
    (ROOT / "EXECUTION_AUDIT.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print(json.dumps(audit["summary"], indent=2))


if __name__ == "__main__":
    main()
