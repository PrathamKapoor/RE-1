"""Evidence-first external process execution and persistent JSONL ledger."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

SCHEMA_VERSION = 1
ROUTES = {
    "codex": {"provider": "ChatGPT/Codex", "model": "gpt-6.2-sol"},
    "gemini": {"provider": "Google Antigravity", "model": "gemini-4-hydrogen-high"},
    "nemotron": {"provider": "OpenRouter", "model": "openrouter/nvidia/nemotron-3.5-super-vl:free"},
    "flash": {"provider": "OpenCode Zen", "model": "opencode/hy4-flash-free"},
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def json_lines(path: Path):
    if not path.exists():
        return
    with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            try:
                value = json.loads(line)
            except (json.JSONDecodeError, UnicodeError):
                continue
            if isinstance(value, dict):
                yield value


@contextmanager
def _file_lock(handle):
    lock_path = Path(handle.name + ".lock")
    deadline = time.monotonic() + 10
    while True:
        try:
            os.mkdir(lock_path)
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - lock_path.stat().st_mtime > 60:
                    lock_path.rmdir()
                    continue
            except (FileNotFoundError, PermissionError):
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Could not acquire ledger lock: {lock_path}")
            time.sleep(0.01)
    try:
        yield
    finally:
        lock_path.rmdir()


def append_event(path: str | Path, event: dict) -> dict:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(event)
    payload.setdefault("schema_version", SCHEMA_VERSION)
    with destination.open("a", encoding="utf-8", newline="\n") as handle, _file_lock(handle):
        handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return payload


def parse_codex_log(path: str | Path) -> dict:
    result = {"provider_request_id": None, "token_usage": None,
              "token_usage_scope": None, "session_error": None}
    for event in json_lines(Path(path)) or ():
        if event.get("type") == "thread.started":
            result["provider_request_id"] = event.get("thread_id")
        elif event.get("type") == "turn.completed" and isinstance(event.get("usage"), dict):
            result["token_usage"] = event["usage"]
            result["token_usage_scope"] = "final_turn_completed"
        elif event.get("type") in {"error", "turn.failed"}:
            result["session_error"] = event
    return result


def parse_agy_log(path: str | Path) -> dict:
    result = {"provider_request_id": None, "token_usage": None,
              "token_usage_scope": None, "duration_seconds": None,
              "session_error": None}
    path = Path(path)
    if not path.exists():
        return result
    try:
        event = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return result
    if not isinstance(event, dict):
        return result
    result["provider_request_id"] = event.get("conversation_id")
    if isinstance(event.get("usage"), dict):
        result["token_usage"] = event["usage"]
        result["token_usage_scope"] = "cli_reported_total"
    if isinstance(event.get("duration_seconds"), (int, float)):
        result["duration_seconds"] = event["duration_seconds"]
    if event.get("status") != "SUCCESS" or event.get("denied_actions"):
        result["session_error"] = {
            "status": event.get("status"),
            "denied_actions": event.get("denied_actions"),
        }
    return result


def parse_opencode_log(path: str | Path) -> dict:
    result = {"provider_request_id": None, "token_usage": None,
              "token_usage_scope": None, "duration_seconds": None,
              "started_at": None, "ended_at": None, "session_error": None,
              "tool_paths": []}
    first_ms = last_ms = None
    usage = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
    seen_usage = False
    for event in json_lines(Path(path)) or ():
        timestamp = event.get("timestamp")
        if isinstance(timestamp, (int, float)):
            first_ms = timestamp if first_ms is None else first_ms
            last_ms = timestamp if last_ms is None else max(last_ms, timestamp)
        result["provider_request_id"] = result["provider_request_id"] or event.get("sessionID")
        part = event.get("part")
        if not isinstance(part, dict):
            part = {}
        result["provider_request_id"] = result["provider_request_id"] or part.get("sessionID")
        if event.get("type") == "step_finish":
            tokens = part.get("tokens")
            if isinstance(tokens, dict):
                seen_usage = True
                for key in ("input", "output", "reasoning"):
                    if isinstance(tokens.get(key), (int, float)):
                        usage[key] += tokens[key]
                cache = tokens.get("cache")
                if isinstance(cache, dict):
                    for key in ("read", "write"):
                        if isinstance(cache.get(key), (int, float)):
                            usage["cache"][key] += cache[key]
        elif event.get("type") == "error":
            result["session_error"] = event.get("error", event)
        if event.get("type") == "tool_use" and part.get("tool") in {"write", "edit"}:
            input_data = part.get("state", {}).get("input", {})
            tool_path = input_data.get("path")
            if isinstance(tool_path, str):
                result["tool_paths"].append(tool_path)
    if seen_usage:
        result["token_usage"] = usage
        result["token_usage_scope"] = "sum_step_finish_tokens"
    if first_ms is not None:
        result["started_at"] = datetime.fromtimestamp(first_ms / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
        result["ended_at"] = datetime.fromtimestamp(last_ms / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
        result["duration_seconds"] = max(0.0, (last_ms - first_ms) / 1000)
    return result


def _git(worktree: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(worktree), *args], capture_output=True, check=False)


def _sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def git_snapshot(worktree: str | Path) -> dict:
    worktree = Path(worktree)
    process = _git(worktree, "rev-parse", "HEAD")
    if process.returncode != 0:
        return {"head": None, "files": {}}
    head = process.stdout.decode().strip()
    paths = set()
    for args in (("diff", "--name-only", "-z"), ("ls-files", "--others", "--exclude-standard", "-z")):
        result = _git(worktree, *args)
        if result.returncode == 0:
            paths.update(item for item in result.stdout.decode("utf-8", errors="replace").split("\0") if item)
    return {"head": head, "files": {path: _sha256(worktree / path) for path in sorted(paths)}}


def git_changes(before: dict, after: dict) -> dict:
    changes = []
    for path in sorted(set(before.get("files", {})) | set(after.get("files", {}))):
        old = before.get("files", {}).get(path)
        new = after.get("files", {}).get(path)
        if old == new:
            continue
        changes.append({"path": path, "change": "created" if old is None else "modified" if new is not None else "deleted",
                        "sha256_before": old, "sha256_after": new})
    return {
        "head_before": before.get("head"),
        "head_after": after.get("head"),
        "worker_commits": [] if before.get("head") == after.get("head") else [after.get("head")],
        "files": changes,
    }


def _runtime_executable(name: str) -> str:
    candidates = (name + ".cmd", name) if os.name == "nt" else (name,)
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return name


def build_command(runtime: str, worktree: Path, prompt: str, log_dir: Path,
                  continue_session: bool = False, gemini_plan: bool = False) -> list[str]:
    if runtime == "codex":
        return [_runtime_executable("codex"), "exec", "-C", str(worktree), "--sandbox", "workspace-write",
                "-m", ROUTES[runtime]["model"], "-c", 'model_reasoning_effort="medium"',
                "--json", "-o", str(log_dir / "final.md"), "-"]
    if runtime == "gemini":
        return [_runtime_executable("agy"), "--sandbox", "--dangerously-skip-permissions", "--mode",
                "plan" if gemini_plan else "accept-edits", "--model", ROUTES[runtime]["model"],
                "--effort", "high", "--output-format", "json", "--print-timeout", "0",
                "--print=" + prompt]
    if runtime in {"nemotron", "flash"}:
        command = [_runtime_executable("opencode"), "run", "--standalone", "--auto", "--format", "json",
                   "--model", ROUTES[runtime]["model"]]
        if continue_session:
            command.append("--continue")
        command.append(prompt)
        return command
    raise ValueError(f"Unsupported runtime: {runtime}")


def _sanitize_command(command: list[str], prompt: str) -> list[str]:
    sanitized = []
    for argument in command:
        sanitized.append("<prompt>" if argument == prompt or argument == "--print=" + prompt else argument)
    return sanitized


def _bounded_tree_kill(process: subprocess.Popen) -> str:
    if os.name == "nt":
        killer = subprocess.Popen(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            killer.wait(timeout=5)
        except subprocess.TimeoutExpired:
            killer.kill()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        return "root_exit_only"
    try:
        os.killpg(process.pid, 9)
    except (ProcessLookupError, PermissionError):
        process.kill()
    process.wait(timeout=5)
    return "process_group_signalled"


def make_usage_event(record: dict) -> dict:
    runtime = record["runtime"]
    route_id = {"codex": "A1", "gemini": "A2", "nemotron": "A3", "flash": "A4"}.get(runtime)
    raw = record.get("token_usage")
    tokens = None
    scope = "total_unavailable"
    if runtime == "gemini" and isinstance(raw, dict) and type(raw.get("total_tokens")) is int:
        tokens = raw["total_tokens"]
        scope = "provider_reported_total"
    elif runtime in {"nemotron", "flash"} and isinstance(raw, dict):
        tokens = sum(raw.get(key, 0) for key in ("input", "output", "reasoning"))
        scope = "sum_step_finish_tokens"
    elif runtime == "codex" and isinstance(raw, dict) and type(raw.get("total_tokens")) is int:
        tokens = raw["total_tokens"]
        scope = "provider_reported_total"
    return {
        "event": "execution_completed", "event_id": record["invocation_id"],
        "invocation_id": record["invocation_id"], "task_id": record["task_id"],
        "route_id": route_id, "occurred_at": record["ended_at"],
        "status": record["status"], "duration_seconds": record["duration_seconds"],
        "tokens": tokens, "token_total_scope": scope, "token_usage": raw,
        "execution_kind": record.get("execution_kind", "external_process"),
    }


def run_worker(*, task_id: str, runtime: str, worktree: str | Path, prompt: str,
               log_dir: str | Path, ledger_path: str | Path,
               argv: list[str] | None = None, duration_budget: int = 900,
               continue_session: bool = False, gemini_plan: bool = False,
               env: dict | None = None) -> dict:
    if runtime not in ROUTES:
        raise ValueError(f"Unsupported runtime: {runtime}")
    worktree = Path(worktree).resolve()
    log_dir = Path(log_dir).resolve()
    log_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(ledger_path)
    invocation_id = f"{task_id}-{uuid.uuid4().hex[:12]}"
    command = list(argv) if argv is not None else build_command(
        runtime, worktree, prompt, log_dir, continue_session, gemini_plan)
    before = git_snapshot(worktree)
    started_wall = utc_now()
    started = time.monotonic()
    process = None
    spawn_error = None
    stdout_path = log_dir / ("stdout.json" if runtime == "gemini" else "stdout.jsonl")
    stderr_path = log_dir / "stderr.log"
    append_event(ledger_path, {
        "event": "execution_started", "invocation_id": invocation_id,
        "execution_kind": "external_process", "task_id": task_id,
        "runtime": runtime, **ROUTES[runtime], "worktree": str(worktree),
        "started_at": started_wall, "command": _sanitize_command(command, prompt),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "duration_budget_seconds": duration_budget,
        "evidence": {"stdout": str(stdout_path), "stderr": str(stderr_path)},
    })
    with stdout_path.open("w", encoding="utf-8", newline="") as stdout, stderr_path.open("w", encoding="utf-8", newline="") as stderr:
        try:
            process = subprocess.Popen(
                command, cwd=str(worktree), stdin=subprocess.PIPE if runtime == "codex" else subprocess.DEVNULL,
                stdout=stdout, stderr=stderr, text=True, encoding="utf-8", errors="replace",
                env=env, start_new_session=os.name != "nt",
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )
            try:
                process.communicate(input=prompt if runtime == "codex" else None, timeout=duration_budget)
            except subprocess.TimeoutExpired:
                spawn_error = {"class": "timeout", "cleanup_confirmation": _bounded_tree_kill(process)}
        except (OSError, ValueError) as exc:
            spawn_error = {"class": type(exc).__name__, "message": str(exc)}
    duration = time.monotonic() - started
    exit_code = process.returncode if process is not None else None
    if runtime == "codex":
        parsed = parse_codex_log(stdout_path)
    elif runtime == "gemini":
        parsed = parse_agy_log(stdout_path)
    else:
        parsed = parse_opencode_log(stdout_path)
    after = git_snapshot(worktree)
    git = git_changes(before, after)
    files = git.pop("files")
    tracked = {str((worktree / item["path"]).resolve()) for item in files}
    for raw_path in dict.fromkeys(parsed.get("tool_paths", [])):
        path = Path(raw_path)
        resolved = (path if path.is_absolute() else worktree / path).resolve()
        if str(resolved) in tracked:
            continue
        tracked.add(str(resolved))
        files.append({
            "path": str(resolved), "change": "created_or_modified",
            "evidence": "provider_tool_event", "sha256_after": _sha256(resolved),
            "outside_worktree": not resolved.is_relative_to(worktree),
        })
    status = "failed" if spawn_error or exit_code != 0 else "completed"
    if spawn_error and spawn_error.get("class") == "timeout":
        status = "timed_out"
    record = {
        "event": "execution_finished", "invocation_id": invocation_id,
        "execution_kind": "external_process", "task_id": task_id,
        "runtime": runtime, **ROUTES[runtime], "worktree": str(worktree),
        "started_at": started_wall, "ended_at": utc_now(),
        "duration_seconds": round(duration, 6), "process_id": process.pid if process else None,
        "exit_code": exit_code, "status": status, "error": spawn_error or parsed.get("session_error"),
        "provider_request_id": parsed.get("provider_request_id"),
        "token_usage": parsed.get("token_usage"),
        "token_usage_scope": parsed.get("token_usage_scope"),
        "files": files, "git": git,
        "evidence": {"stdout": str(stdout_path), "stderr": str(stderr_path)},
    }
    append_event(ledger_path, record)
    append_event(ledger_path, make_usage_event(record))
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--runtime", required=True, choices=sorted(ROUTES))
    parser.add_argument("--worktree", required=True, type=Path)
    parser.add_argument("--prompt-file", required=True, type=Path)
    parser.add_argument("--log-dir", required=True, type=Path)
    parser.add_argument("--ledger", type=Path, default=Path("state/execution-ledger.jsonl"))
    parser.add_argument("--duration-budget", type=int, default=900)
    parser.add_argument("--continue", dest="continue_session", action="store_true")
    parser.add_argument("--gemini-plan", action="store_true")
    parser.add_argument("--attach", action="append", type=Path, default=[],
                        help="Attach a file to an OpenCode prompt; repeat for multiple images")
    args = parser.parse_args()
    argv = None
    if args.attach:
        if args.runtime not in {"nemotron", "flash"}:
            parser.error("--attach is supported only for OpenCode runtimes")
        prompt = args.prompt_file.read_text(encoding="utf-8-sig")
        argv = build_command(args.runtime, args.worktree.resolve(), prompt, args.log_dir.resolve(),
                             args.continue_session, args.gemini_plan)
        for attachment in args.attach:
            argv[-1:-1] = ["--file", str(attachment.resolve())]
    record = run_worker(
        task_id=args.task_id, runtime=args.runtime, worktree=args.worktree,
        prompt=args.prompt_file.read_text(encoding="utf-8-sig"), log_dir=args.log_dir,
        ledger_path=args.ledger, duration_budget=args.duration_budget, argv=argv,
        continue_session=args.continue_session, gemini_plan=args.gemini_plan,
    )
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return record["exit_code"] if isinstance(record["exit_code"], int) else 1


if __name__ == "__main__":
    sys.exit(main())
