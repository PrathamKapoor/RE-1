"""Milestone outcomes are measured state transitions, not recorded intentions."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Callable

from .errors import TransitionError
from .telemetry import as_evidence
from .report import AttemptLog, EvidenceLog

F5 = 0x74
E = 0x45
W = 0x57
S, A, D = 0x53, 0x41, 0x44
POSITION_TOLERANCE = 0.14
POSITION_PULSE_LIMIT = 24
POSITION_STALL_LIMIT = 3


@dataclass(frozen=True)
class Step:
    kind: str
    value: object
    label: str
    seconds: float = 0.0
    dx: int = 0
    dy: int = 0


@dataclass(frozen=True)
class Milestone:
    name: str
    steps: tuple[Step, ...]
    predicate: Callable[[dict, dict], bool]
    description: str
    collect_on_e: bool = True  # test-double hook; never used by the real harness
    flush: bool = True
    baseline: bool = True
    live: bool = False


def _wait_for_checkpoint(telemetry, previous, *, timeout: float,
                         sleeper: Callable[[float], None]):
    deadline = time.monotonic() + timeout
    while True:
        current = telemetry.read_latest()
        if current is not None and (previous is None or current.path.name > previous.path.name):
            return current
        if time.monotonic() >= deadline:
            return None
        sleeper(min(0.05, max(0.0, deadline - time.monotonic())))


def _follow_waypoints(step, inputs, telemetry, current, *, sleeper, timeout, fail):
    for target in step.value:
        best = math.dist(current.data["position"][::2], target)
        stalled = pulses = 0
        error = best
        while error > POSITION_TOLERANCE:
            if stalled >= POSITION_STALL_LIMIT:
                fail(current, f"{step.label}: no progress toward waypoint {target}")
            if pulses >= POSITION_PULSE_LIMIT:
                fail(current, f"{step.label}: pulse limit reached for waypoint {target}")

            x, _, z = current.data["position"]
            yaw = current.data.get("yaw")
            if type(yaw) not in (int, float) or not math.isfinite(yaw):
                fail(current, f"{step.label}: invalid live yaw")
            dx, dz = target[0] - x, target[1] - z
            forward = -dx * math.sin(yaw) - dz * math.cos(yaw)
            right = dx * math.cos(yaw) - dz * math.sin(yaw)
            if abs(forward) >= abs(right):
                key, remaining = (W if forward > 0 else S), abs(forward)
            else:
                key, remaining = (D if right > 0 else A), abs(right)
            # Under-correct near the target to leave room for input timing jitter.
            inputs.hold((key,), max(0.06, min(0.24, remaining / 4.0)), step.label)
            pulses += 1

            # A revision published during the hold could still describe motion
            # in flight. Advance past the revision visible after key release.
            cursor = telemetry.read_latest() or current
            after = _wait_for_checkpoint(telemetry, cursor, timeout=timeout, sleeper=sleeper)
            if after is None:
                fail(current, f"{step.label}: no fresh live telemetry after pulse toward {target}")
            current = after
            error = math.dist(current.data["position"][::2], target)
            if best - error >= 0.015:
                best, stalled = error, 0
            else:
                stalled += 1


def run_milestone(milestone: Milestone, inputs, capture, telemetry,
                  attempts: AttemptLog, evidence: EvidenceLog, *,
                  sleeper: Callable[[float], None] = time.sleep,
                  checkpoint_timeout: float = 2.0) -> dict:
    """Perform physical steps and verify the measured state transition."""
    try:
        return _measure_milestone(milestone, inputs, capture, telemetry, attempts, evidence,
                                  sleeper=sleeper, checkpoint_timeout=checkpoint_timeout)
    except BaseException:
        inputs.release_all(f"failure during {milestone.name}")
        raise


def _measure_milestone(milestone, inputs, capture, telemetry, attempts, evidence, *,
                       sleeper, checkpoint_timeout):
    attempt_start = len(attempts.attempts)
    evidence_start = len(evidence.records)
    previous = telemetry.read_latest()
    if milestone.baseline:
        inputs.tap(F5, label="F5 baseline checkpoint")
        before = _wait_for_checkpoint(telemetry, previous, timeout=checkpoint_timeout,
                                      sleeper=sleeper)
    elif milestone.live and previous is None:
        before = _wait_for_checkpoint(telemetry, previous, timeout=checkpoint_timeout,
                                      sleeper=sleeper)
    else:
        before = previous
    if before is None:
        raise TransitionError(f"{milestone.name}: no baseline checkpoint was written",
                              {"name": milestone.name, "pass": False})

    def outcome(passed: bool, after_snapshot, message: str = "") -> dict:
        return {
            "name": milestone.name,
            "pass": passed,
            "checked": milestone.description,
            "before": before.data,
            "after": after_snapshot.data if after_snapshot else None,
            "before_sha256": before.sha256,
            "before_path": str(before.path),
            "after_sha256": after_snapshot.sha256 if after_snapshot else "",
            "attempt_ids": [a["id"] for a in attempts.attempts[attempt_start:]],
            "evidence": list(evidence.records[evidence_start:]),
            "telemetry": as_evidence(after_snapshot, telemetry.sandbox),
            "failure": message,
        }

    def fail(snapshot, message):
        message = f"{milestone.name}: {message}"
        raise TransitionError(message, outcome(False, snapshot, message))

    positioned = False
    for step in milestone.steps:
        if step.kind == "tap":
            inputs.tap(step.value, step.label)
        elif step.kind == "hold":
            inputs.hold(step.value, step.seconds, step.label)
        elif step.kind == "position":
            if not milestone.live or milestone.baseline or milestone.flush:
                fail(None, "feedback positioning requires a live milestone without F5")
            _follow_waypoints(step, inputs, telemetry, telemetry.read_latest() or before,
                              sleeper=sleeper, timeout=checkpoint_timeout, fail=fail)
            positioned = True
        elif step.kind == "mouse_button":
            inputs.mouse_button(step.value, bool(step.dx), step.label)
        elif step.kind == "mouse_move":
            inputs.mouse_move(step.dx, step.dy, step.label)
        elif step.kind == "capture":
            capture.capture(step.value)
        else:
            raise TransitionError(f"{milestone.name}: unknown step {step.kind!r}")
    if milestone.flush:
        inputs.tap(F5, label="F5 flush milestone state")
        after = _wait_for_checkpoint(telemetry, before, timeout=checkpoint_timeout,
                                     sleeper=sleeper)
    elif milestone.live:
        # Positioning samples precede the milestone interaction. Measure the
        # outcome in a revision published after the physical steps finish.
        cursor = (telemetry.read_latest() or before) if positioned else before
        after = _wait_for_checkpoint(telemetry, cursor, timeout=checkpoint_timeout,
                                     sleeper=sleeper)
    else:
        after = telemetry.read_latest()

    if after is None or ((not milestone.live or milestone.flush) and after.path.name <= before.path.name):
        failed = outcome(False, None, f"{milestone.name}: no new checkpoint after milestone")
        raise TransitionError(failed["failure"], failed)
    passed = bool(milestone.predicate(before.data, after.data))
    result = outcome(passed, after, "" if passed else
                     f"{milestone.name}: expected transition did not occur")
    if not passed:
        raise TransitionError(result["failure"], result)
    return result


def reconstruction_route() -> tuple[Milestone, ...]:
    """Reference route skeleton; distances require calibration for a packaged build.

    All steps are physical inputs. State checks read only checkpoints the game
    wrote itself. This route is a starting point, not evidence of a completed
    campaign, and is intentionally short so a build change cannot silently
    turn it into a five-minute unattended demo.
    """
    return (
        Milestone("west-start", (
            Step("capture", "01-west-start.png", "game-only start"),
        ), lambda before, after: (after["room"] == "west" and not after["acquired"]
                                  and not after["powered"] and not after["doors"]["partition"]),
           "Fresh west-room start"),
        Milestone("fuse-acquired", (
            Step("hold", (W,), "W toward fuse", seconds=2.0),
            Step("tap", E, "E collect fuse"),
            Step("capture", "02-fuse.png", "game-only fuse state"),
        ), lambda before, after: ("west_fuse" in after["acquired"]
                                  and "west_fuse" not in before["acquired"]
                                  and after["inventory"].get("fuse") == 1), "Fuse acquired by physical E"),
        Milestone("relay-powered", (
            Step("hold", (W,), "W toward relay", seconds=1.2),
            Step("tap", E, "E install fuse"),
            Step("capture", "03-relay.png", "game-only relay state"),
        ), lambda before, after: bool(after.get("powered")) and not bool(before.get("powered")),
           "Relay powered by physical E"),
    )
