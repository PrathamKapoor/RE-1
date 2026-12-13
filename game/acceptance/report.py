"""Attempt/outcome separation and gate that rejects fabricated acceptance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .telemetry import CHECKPOINT_NAME

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class AttemptLog:
    """Physical inputs and captures: intent, never a result."""

    attempts: list[dict] = field(default_factory=list)

    def add(self, kind: str, label: str, **fields: Any) -> dict:
        attempt = {
            "id": f"a-{len(self.attempts) + 1:04d}",
            "kind": kind,
            "label": label,
            "timestamp": utc_now(),
            "focus_verified": bool(fields.pop("focus_verified", True)),
        }
        attempt.update(fields)
        self.attempts.append(attempt)
        return attempt

    def ids(self) -> list[str]:
        return [a["id"] for a in self.attempts]


@dataclass
class EvidenceLog:
    """Game-only external captures and focus-loss markers."""

    records: list[dict] = field(default_factory=list)

    def add(self, record: dict) -> dict:
        entry = dict(record)
        entry.setdefault("timestamp", utc_now())
        self.records.append(entry)
        return entry

    def files(self) -> list[str]:
        return [r["file"] for r in self.records if r.get("file")]


def _artifact(path, root, digest, label, problems):
    if not isinstance(digest, str) or not SHA256.fullmatch(digest):
        problems.append(f"{label} has no exact sha256")
        return None
    try:
        candidate = Path(path).resolve(strict=True)
        if not Path(path).is_absolute() or not candidate.is_relative_to(Path(root).resolve()):
            problems.append(f"{label} path is outside the run directory")
            return None
        raw = candidate.read_bytes()
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        problems.append(f"{label} is unreadable: {exc}")
        return None
    if hashlib.sha256(raw).hexdigest() != digest:
        problems.append(f"{label} sha256 does not match the file")
        return None
    return raw


def _verify_checkpoint(path, root, digest, state, label, problems):
    raw = _artifact(path, root, digest, label, problems)
    if raw is None:
        return
    try:
        if (not CHECKPOINT_NAME.fullmatch(Path(path).name) or not isinstance(state, dict)
                or json.loads(raw) != state):
            problems.append(f"{label} state does not match the recorded checkpoint state")
    except ValueError:
        problems.append(f"{label} is not readable checkpoint JSON")


def verify_report(report: dict) -> list[str]:
    """Return evidence and consistency problems that prevent acceptance."""
    if not isinstance(report, dict):
        return ["report is not a JSON object"]

    problems: list[str] = []

    def object_field(container, key):
        value = container.get(key, {})
        if not isinstance(value, dict):
            problems.append(f"{key} must be an object")
            return {}
        return value

    def list_field(container, key):
        value = container.get(key, [])
        if not isinstance(value, list):
            problems.append(f"{key} must be a list")
            return []
        return value

    provenance = object_field(report, "provenance")
    for key, pattern in (("package_sha256", SHA256), ("executable_sha256", SHA256),
                         ("source_commit", COMMIT)):
        value = provenance.get(key)
        if not isinstance(value, str) or not pattern.fullmatch(value):
            problems.append(f"provenance has no exact {key}")

    sandbox = object_field(report, "sandbox")
    save_root = sandbox.get("save_root")
    if (not sandbox.get("run_id") or sandbox.get("fresh") is not True
            or not isinstance(save_root, str) or not save_root):
        problems.append("sandbox has no fresh isolated save root")
    window = object_field(report, "window")
    if any(type(window.get(key)) is not int or window[key] <= 0
           for key in ("hwnd", "owner_pid")):
        problems.append("report has no owned game window")

    attempts = list_field(report, "attempts")
    outcomes = list_field(report, "outcomes")
    failures = list_field(report, "failures")
    if not outcomes:
        problems.append("no verified outcomes; attempts and screenshots are not outcomes")

    attempt_ids = set()
    for attempt in attempts:
        if not isinstance(attempt, dict):
            problems.append("attempt must be an object")
            continue
        identifier = attempt.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in attempt_ids:
            problems.append("attempt has an invalid or duplicate id")
        else:
            attempt_ids.add(identifier)
        if attempt.get("focus_verified") is not True:
            problems.append(f"attempt {identifier} was not focus-verified")
        if "pass" in attempt or "outcome" in attempt:
            problems.append(f"attempt {identifier} carries a pass/outcome claim")

    def verify_capture(item, label, *, allow_marker=False):
        if not isinstance(item, dict):
            problems.append(f"{label} evidence record is malformed")
            return
        if item.get("full_desktop") is not False or item.get("capture_method") == "desktop":
            problems.append(f"{label} evidence can include unrelated desktop content")
        if (item.get("hwnd") != window.get("hwnd") or item.get("owner_pid") != window.get("owner_pid")
                or item.get("build_sha256") != provenance.get("package_sha256")):
            problems.append(f"{label} capture is not bound to the owned window and pinned build")
        if allow_marker and item.get("skipped") is True:
            return
        if (item.get("focus_verified") is not True or item.get("skipped")
                or item.get("capture_method") not in ("engine", "game_window_client")):
            problems.append(f"{label} has no focus-verified game-only capture")
        _artifact(item.get("path"), sandbox.get("evidence"), item.get("sha256"),
                  f"{label} capture", problems)

    for item in list_field(report, "evidence"):
        verify_capture(item, "run", allow_marker=True)

    for index, outcome in enumerate(outcomes):
        if not isinstance(outcome, dict):
            problems.append("outcome must be an object")
            continue
        name = outcome.get("name", f"outcome-{index}")
        label = f"outcome {name}"
        if outcome.get("pass") is not True:
            problems.append(f"{label} did not pass")
        ids = list_field(outcome, "attempt_ids")
        if not ids or any(not isinstance(a, str) or a not in attempt_ids for a in ids):
            problems.append(f"{label} has no matching attempt ids")
        telemetry = object_field(outcome, "telemetry")
        if telemetry.get("save_root") != save_root or telemetry.get("available") is not True:
            problems.append(f"{label} telemetry has no isolated checkpoint path")
        before, after = outcome.get("before_path"), telemetry.get("path")
        if not isinstance(before, str) or not isinstance(after, str) or Path(before).name >= Path(after).name:
            problems.append(f"{label} has no advancing checkpoint revision")
        if telemetry.get("sha256") != outcome.get("after_sha256"):
            problems.append(f"{label} telemetry sha256 conflicts with the outcome")
        _verify_checkpoint(before, save_root, outcome.get("before_sha256"),
                           outcome.get("before"), f"{label} baseline checkpoint", problems)
        _verify_checkpoint(after, save_root, telemetry.get("sha256"),
                           outcome.get("after"), f"{label} telemetry checkpoint", problems)

        evidence = list_field(outcome, "evidence")
        if not evidence:
            problems.append(f"{label} has no game-only evidence record")
        for item in evidence:
            verify_capture(item, label)

    for failure in failures:
        problems.append(f"recorded failure: {failure}")

    summary = object_field(report, "summary")
    for key, length in (("attempts_count", len(attempts)), ("outcomes_count", len(outcomes))):
        if key in summary and (type(summary[key]) is not int or summary[key] != length):
            problems.append(f"summary {key} does not match the log")
    if (summary.get("pass") is True or summary.get("passed") is True) and problems:
        problems.append("summary claims pass despite invalid evidence or failed outcomes")
    if report.get("passed") is True and problems:
        problems.append("report claims pass despite invalid evidence or failed outcomes")
    if (summary.get("pass", True) is not True or summary.get("passed", True) is not True
            or report.get("passed", True) is not True or report.get("status", "passed") != "passed"):
        problems.append("report or summary records an invalid or failed verdict")
    return problems


def finalise(report: dict) -> dict:
    """Set summary/status from evidence only; never from attempt labels."""
    attempts = report.get("attempts", [])
    outcomes = report.get("outcomes", [])
    failures = report.get("failures", [])
    problems = verify_report(report)
    passed = not problems and not failures and bool(outcomes)
    report["summary"] = {
        "attempts_count": len(attempts),
        "outcomes_count": len(outcomes),
        "failed_outcomes": sum(1 for o in outcomes if not o.get("pass")),
        "failures": len(failures),
        "verification_problems": problems,
        "pass": passed,
    }
    report["passed"] = passed
    report["status"] = "passed" if passed else "failed"
    return report
