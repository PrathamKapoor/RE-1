"""Physical OS-input acceptance for the packaged Blackwood House mansion."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

from .milestones import Milestone, Step
from .runner import PhysicalAcceptanceRunner
from .win32 import Win32Platform

A, D, W, S = 0x41, 0x44, 0x57, 0x53
E, F5, F9, ESC, SHIFT = 0x45, 0x74, 0x78, 0x1B, 0xA0
TAB, DOWN, ENTER = 0x09, 0x28, 0x0D
WALK = 2.65
ROOMS = frozenset({"entrance", "dining", "west_hall", "storage", "library", "landing", "safe"})


def move(key, label, metres, running=False):
    keys = (SHIFT, key) if running else (key,)
    speed = 4.55 if running else WALK
    return Step("hold", keys, label, seconds=round(metres / speed, 3))


def tap(key, label):
    return Step("tap", key, label)


def shot(name):
    return Step("capture", name, "game-only " + name)


def survey(name, label, filename):
    return Milestone(name, (
        Step("survey", None, label),
        Step("heading", (0.0, 0.0), "restore heading after " + label),
        shot(filename),
    ), lambda before, after: after["room"] == before["room"]
                  and after["position"] == before["position"]
                  and abs(after["yaw"]) < 0.035 and not after["paused"],
                  "Full physical camera survey preserves room and position: " + label,
                  baseline=False, flush=False, live=True)


def near(data, target, tolerance=0.78):
    return math.dist(data["position"], target) <= tolerance


def distance(before, after):
    return math.dist(before["position"], after["position"])


def same_resources(before, after):
    keys = ("inventory", "acquired", "doors", "powered", "completed", "health", "ammo", "storage")
    return all(before.get(key) == after.get(key) for key in keys)


def forward_motion(before, after):
    dx = after["position"][0] - before["position"][0]
    dz = after["position"][2] - before["position"][2]
    yaw = after["yaw"]
    return dx * -math.sin(yaw) + dz * -math.cos(yaw)


def route() -> tuple[Milestone, ...]:
    return (
        Milestone("physical-new-game", (
            Step("hold", (0x0D,), "Enter New Game attempt 1", seconds=0.25),
            Step("hold", (0x0D,), "Enter New Game attempt 2", seconds=0.25),
            Step("hold", (0x0D,), "Enter New Game attempt 3", seconds=0.25),
            shot("01-new-game.png"),
        ), lambda before, after: before.get("ui_mode") == "main"
                  and after.get("ui_mode") == "none" and not after.get("paused"),
                  "Physical Enter starts New Game from the normal main menu",
                  baseline=False, flush=False, live=True),
        Milestone("fresh-launch", (shot("01-fresh-launch.png"),),
                  lambda before, after: after["room"] == "entrance" and after["health"] == 100
                  and after["ammo"] == 8 and not after["acquired"],
                  "Fresh entrance launch with health, ammunition, and empty inventory"),
        survey("entrance-survey", "survey entrance hall", "01b-entrance-survey.png"),
        Milestone("changed-heading-movement", (
            Step("mouse_move", None, "camera right", dx=110, dy=-8),
            move(W, "move at changed heading", 0.5), shot("02-changed-heading.png"),
        ), lambda before, after: abs(after["yaw"]) > 0.05 and forward_motion(before, after) > 0.20,
                  "Mouse look changes yaw and movement follows the new heading",
                  baseline=False, flush=False, live=True),
        Milestone("walk-speed", (
            Step("mouse_move", None, "camera return", dx=-110, dy=8),
            move(W, "walk forward", 1.60), shot("02b-walk-speed.png"),
        ), lambda before, after: abs(after["yaw"]) < 0.02 and 0.40 < distance(before, after) < 2.50,
                  "Walking speed is measured after returning the camera",
                  baseline=False, flush=False, live=True),
        Milestone("sprint-speed", (
            move(W, "sprint forward", 2.5, running=True), shot("02c-sprint-speed.png"),
        ), lambda before, after: 1.50 < distance(before, after) < 3.40,
                  "Sprint covers more distance than the measured walk",
                  baseline=False, flush=False, live=True),
        Milestone("locomotion-checkpoint-restore", (
            tap(F9, "restore initial checkpoint"), shot("02d-locomotion-restored.png"),
        ), lambda before, after: near(after, (0.0, 0.0, 1.8)) and abs(after["yaw"]) < 0.02
                  and after["shots"] == 0,
                  "Initial checkpoint restores position and heading after locomotion tests",
                  baseline=False, flush=False, live=True),
        Milestone("move-to-dining", (
            Step("position", ((-2.40, 1.80), (-2.40, 0.00)),
                 "strafe and approach the dining door"),
            shot("04-camera-relative-run.png"),
        ), lambda before, after: near(after, (-2.4, 0.0, 0.0)),
                  "Camera-relative strafe and run to the dining door",
                  baseline=False, flush=False, live=True),
        Milestone("dining-open", (tap(E, "open dining doors"), shot("04b-dining-open.png"),),
                  lambda before, after: after["doors"]["dining_double"] and not before["doors"]["dining_double"],
                  "Dining doors opened by physical interaction",
                  baseline=False, flush=False, live=True),
        Milestone("shoulder-aim", (
            Step("mouse_button", "right", "aim down", dx=1), shot("02-shoulder-aim.png"),
        ), lambda before, after: after["aim"] > 0.35 and after["shots"] == before["shots"]
                  and after["ammo"] == before["ammo"],
                  "Shoulder aiming engages without firing in a clear gameplay area",
                  baseline=False, flush=False, live=True),
        Milestone("weapon-fire", (
            Step("mouse_button", "left", "fire down", dx=1),
            Step("mouse_button", "left", "fire up", dx=0),
            Step("mouse_button", "right", "aim up", dx=0), shot("03-weapon-fire.png"),
        ), lambda before, after: after["shots"] == before["shots"] + 1
                  and after["ammo"] == before["ammo"] - 1,
                  "One physical shot increments shots and consumes one charge",
                  baseline=False, flush=False, live=True),
        Milestone("dining-fuse", (
            # Center on the entrance side before crossing, then skirt the table
            # to the south using the path from the earlier successful run.
            Step("position", ((-2.60, 0.15), (-4.60, 0.15), (-4.60, 2.55),
                              (-6.49, 2.55), (-6.49, 2.00)),
                 "center dining doorway and approach fuse"),
            tap(E, "collect ceramic fuse"), shot("05-dining-fuse.png"),
        ), lambda before, after: after["room"] == "dining"
                  and "dining_fuse" not in before["acquired"] and "dining_fuse" in after["acquired"]
                  and after["inventory"].get("fuse") == 1,
                  "Ceramic fuse acquired through physical movement and E",
                  baseline=False, flush=False, live=True),
        survey("dining-survey", "survey dining room", "05c-dining-survey.png"),
        Milestone("service-open", (
            Step("position", ((-4.60, 2.00), (-4.60, -2.00), (-7.00, -2.00), (-7.00, -2.90)),
                 "skirt the dining table and center the service door"),
            tap(E, "open service passage"), shot("05b-service-open.png"),
        ), lambda before, after: after["doors"]["service_passage"],
                  "Service passage opened from a clear approach",
                  baseline=False, flush=False, live=True),
        Milestone("storage-key", (
            Step("position", ((-6.70, -3.40), (-6.70, -4.50), (-6.70, -7.00), (-9.85, -7.00)),
                 "center service exit and approach storage"),
            tap(E, "open storage"),
            Step("position", ((-11.20, -7.00), (-13.40, -7.00)),
                 "cross the opened storage doorway and approach the iron key"),
            tap(E, "collect iron key"), shot("06-storage-key.png"),
        ), lambda before, after: "storage_iron_key" in after["acquired"]
                  and after["inventory"].get("iron_key") == 1,
                  "Storage door opened and iron key collected",
                  baseline=False, flush=False, live=True),
        survey("storage-survey", "survey storage", "06d-storage-survey.png"),
        Milestone("steward-combat", (
            Step("position", ((-11.20, -7.00), (-9.85, -7.00), (-7.00, -7.00)),
                 "return to the west-corridor encounter"),
            Step("mouse_button", "right", "combat aim down", dx=1),
            Step("aim_enemy", None, "track steward before shot 1"),
            Step("mouse_button", "left", "combat shot 1 down", dx=1),
            Step("mouse_button", "left", "combat shot 1 up", dx=0),
            Step("aim_enemy", None, "track steward before shot 2"),
            Step("mouse_button", "left", "combat shot 2 down", dx=1),
            Step("mouse_button", "left", "combat shot 2 up", dx=0),
            Step("aim_enemy", None, "track steward before shot 3"),
            Step("mouse_button", "left", "combat shot 3 down", dx=1),
            Step("mouse_button", "left", "combat shot 3 up", dx=0),
            Step("mouse_button", "right", "combat aim up", dx=0),
            shot("06c-steward-combat.png"),
            Step("heading", (0.0, 0.0), "restore north after combat"),
        ), lambda before, after: before["enemy_health"] > 0 and after["enemy_health"] == 0
                  and after["enemy_state"] == "dead" and after["health"] > 0
                  and after["shots"] == before["shots"] + 3
                  and after["ammo"] == before["ammo"] - 3,
                  "Physical aim and three shots disable the steward while the player survives",
                  baseline=False, flush=False, live=True),
        survey("west-hall-survey", "survey west corridor", "06e-west-hall-survey.png"),
        Milestone("library-unlock", (
            Step("position", ((-7.00, -9.00),), "approach the library after combat"),
            tap(E, "unlock library"), shot("06b-library-unlock.png"),
        ), lambda before, after: after["doors"]["library_lock"]
                  and not after["inventory"].get("iron_key", 0),
                  "Iron key consumed by the library lock",
                  baseline=False, flush=False, live=True),
        Milestone("study-emblem", (
            Step("position", ((-7.00, -11.80), (-5.50, -11.80), (-5.50, -13.50), (-6.40, -13.50)),
                 "enter the library and move around the desk to the emblem"),
            tap(E, "collect study emblem"), shot("07-study-emblem.png"),
        ), lambda before, after: "study_emblem" in after["acquired"]
                  and after["inventory"].get("study_emblem") == 1,
                  "Study emblem collected in the library",
                  baseline=False, flush=False, live=True),
        survey("library-survey", "survey library", "07b-library-survey.png"),
        Milestone("inventory-full", (
            Step("position", ((-5.40, -13.50),), "approach the library charge"),
            tap(E, "attempt full-inventory pickup"),
            shot("08-inventory-full.png"),
        ), lambda before, after: "library_charge" not in after["acquired"]
                  and after["inventory"] == before["inventory"]
                  and after.get("interaction_id") == "library_charge"
                  and "full" in after.get("notice", "").lower(),
                  "Limited inventory rejects an additional resource with a visible reason",
                  baseline=False, flush=False, live=True),
        Milestone("study-arch", (
            Step("position", ((-4.20, -13.50),), "approach the study arch"),
            tap(E, "open study arch"),
            shot("08b-study-arch.png"),
        ), lambda before, after: after["doors"]["study_arch"],
                  "Study arch opened beside the library charge",
                  baseline=False, flush=False, live=True),
        Milestone("upper-locked", (
            Step("position", ((-3.00, -13.50), (0.00, -13.50), (2.60, -13.50)),
                 "climb the study steps and approach the unpowered safe door"),
            tap(E, "try unpowered safe door"),
            Step("position", ((2.00, -13.50),), "step clear of the safe doorway"),
            shot("09-upper-locked.png"),
        ), lambda before, after: after["room"] == "landing" and after["position"][1] > 0.95
                  and not after["doors"]["signal_gate"] and not before["doors"]["signal_gate"]
                  and "no power" in after.get("notice", "").lower(),
                  "Study stairs are traversable and safe door rejects missing power with a reason",
                  baseline=False, flush=False, live=True),
        Milestone("relay-powered", (
            Step("position", ((-3.00, -13.50), (-5.50, -13.50), (-5.50, -11.80),
                              (-7.00, -11.80), (-7.00, -9.00), (-7.00, -7.00),
                              (-7.00, -4.50), (-7.00, -2.50), (-4.60, -2.00),
                              (-4.60, 0.15), (-2.60, 0.15), (1.40, 0.15), (1.40, 0.50)),
                 "backtrack through the library and dining room to the entrance relay"),
            tap(E, "install ceramic fuse"), shot("10-relay-powered.png"),
        ), lambda before, after: after["powered"] and not before["powered"]
                  and not after["inventory"].get("fuse", 0),
                  "Backtracking installs the fuse and powers the upper door",
                  baseline=False, flush=False, live=True),
        Milestone("landing-stairs", (
            Step("position", ((1.40, 0.50), (0.00, 0.50), (0.00, -2.90)),
                 "center the main staircase approach"),
            tap(E, "open upper landing"),
            Step("position", ((0.00, -5.00), (0.00, -10.00)),
                 "climb the centered main staircase"),
            shot("10b-main-stairs.png"),
        ), lambda before, after: after["room"] == "landing" and after["position"][1] > 0.95
                  and after["doors"]["landing_stairs"],
                  "Main staircase is physically traversable after unlocking",
                  baseline=False, flush=False, live=True),
        survey("landing-survey", "survey upper landing", "10d-landing-survey.png"),
        Milestone("safe-door", (
            Step("position", ((0.10, -12.00), (2.60, -12.00), (2.60, -13.50)),
                 "cross the landing and center the safe-room door"),
            tap(E, "unlock safe-room door"), shot("10c-safe-door.png"),
        ), lambda before, after: after["doors"]["signal_gate"],
                  "Powered safe-room door opens with the study emblem",
                  baseline=False, flush=False, live=True),
        Milestone("safe-complete", (
            Step("position", ((4.40, -13.50), (6.00, -13.50), (6.00, -14.40)),
                 "cross the opened safe-room doorway and approach the beacon"),
            tap(E, "secure safe room"), tap(F5, "save safe-room checkpoint"),
            shot("11-safe-room.png"),
        ), lambda before, after: after["room"] == "safe" and after["completed"]
                  and after["powered"]
                  and after.get("checkpoint_file") != before.get("checkpoint_file")
                  and after.get("checkpoint_sha256") != before.get("checkpoint_sha256"),
                  "Safe-room exploration objective completes and writes a new checkpoint",
                  baseline=False, flush=False, live=True),
        survey("safe-survey", "survey safe room", "11c-safe-survey.png"),
        Milestone("move-away", (
            move(A, "move away from checkpoint", 1.8), move(S, "leave beacon", 2.8),
            shot("11b-moved-away.png"),
        ), lambda before, after: near(after, (5.0, 1.08, -12.0), 0.9)
                  and after["position"] != before["position"],
                  "Player moves away from the saved checkpoint", baseline=False, flush=False, live=True),
        Milestone("checkpoint-load", (
            tap(F9, "load checkpoint"), shot("12-checkpoint-restored.png"),
        ), lambda before, after: after["room"] == "safe" and after["completed"]
                  and math.dist(after["position"], before["position"]) > 1.5
                  and near(after, (6.8, 1.08, -14.8), 1.1)
                  and after.get("checkpoint_file") == before.get("checkpoint_file")
                  and after.get("checkpoint_sha256") == before.get("checkpoint_sha256")
                  and same_resources(before, after),
                  "F9 restores the actual safe-room checkpoint after movement",
                  baseline=False, flush=False, live=True),
        Milestone("inventory-open", (
            tap(TAB, "open inventory"), shot("15-inventory.png"),
        ), lambda before, after: after["ui_mode"] == "inventory" and after["paused"]
                  and after["inventory"] == before["inventory"],
                  "Physical Tab opens the carried-item inventory", baseline=False, flush=False, live=True),
        Milestone("inventory-inspect", (
            tap(ENTER, "inspect focused item"), shot("16-item-inspection.png"),
        ), lambda before, after: after["ui_mode"] == "item" and after["paused"],
                  "Physical Enter inspects the focused puzzle item", baseline=False, flush=False, live=True),
        Milestone("inventory-close", (
            tap(ENTER, "return to inventory"), tap(TAB, "close inventory"),
            shot("17-inventory-closed.png"),
        ), lambda before, after: after["ui_mode"] == "none" and not after["paused"]
                  and after["position"] == before["position"],
                  "Physical controls return from inspection to gameplay", baseline=False, flush=False, live=True),
        Milestone("journal-open", (
            tap(ESC, "pause for journal"), tap(DOWN, "focus inventory action"),
            tap(DOWN, "focus journal action"), tap(ENTER, "open journal"),
            shot("18-journal.png"),
        ), lambda before, after: after["ui_mode"] == "journal" and after["paused"],
                  "Physical arrows and Enter open the objective journal", baseline=False, flush=False, live=True),
        Milestone("journal-close", (
            tap(ENTER, "return from journal"), tap(ESC, "resume after journal"),
            shot("19-journal-closed.png"),
        ), lambda before, after: after["ui_mode"] == "none" and not after["paused"],
                  "Journal Back and Escape restore gameplay", baseline=False, flush=False, live=True),
        Milestone("settings-open", (
            tap(ESC, "pause for settings"), tap(DOWN, "focus inventory for settings"),
            tap(DOWN, "focus journal for settings"), tap(DOWN, "focus settings action"),
            tap(ENTER, "open settings"), shot("20-settings.png"),
        ), lambda before, after: after["ui_mode"] == "settings" and after["paused"],
                  "Physical arrows and Enter open settings", baseline=False, flush=False, live=True),
        Milestone("settings-close", (
            tap(ENTER, "return from settings"), tap(ESC, "resume after settings"),
            shot("21-settings-closed.png"),
        ), lambda before, after: after["ui_mode"] == "none" and not after["paused"],
                  "Settings Back and Escape restore gameplay", baseline=False, flush=False, live=True),
        Milestone("pause-open", (
            tap(ESC, "pause"), shot("13-pause.png"),
        ), lambda before, after: before.get("paused") is False
                  and after.get("paused") is True and after.get("ui_mode") == "pause",
                  "Physical Escape opens the pause interface", baseline=False, flush=False, live=True),
        Milestone("pause-resume", (
            tap(ESC, "resume"), shot("14-resume.png"),
        ), lambda before, after: before.get("paused") is True
                  and after.get("paused") is False and after.get("ui_mode") == "none"
                  and after["room"] == before["room"]
                  and math.dist(after["position"], before["position"]) < 0.05,
                  "Physical pause and resume preserve the live gameplay state",
                  baseline=False, flush=False, live=True),
    )


def verify_mansion_report(report: dict) -> list[str]:
    problems: list[str] = []
    expected = route()
    outcomes = report.get("outcomes", [])
    names = [item.get("name") for item in outcomes]
    expected_names = [item.name for item in expected]
    if names != expected_names:
        problems.append(f"mansion route mismatch: expected {expected_names}, got {names}")
        return problems
    if report.get("process_exit_code") != 0:
        problems.append(f"game process exit was {report.get('process_exit_code')}, expected 0")
    attempts = {item["id"]: item for item in report.get("attempts", [])}
    for milestone, outcome in zip(expected, outcomes):
        before, after = outcome.get("before"), outcome.get("after")
        if outcome.get("pass") is not True or not isinstance(before, dict) or not isinstance(after, dict):
            problems.append(f"{milestone.name}: missing or failed measured outcome")
            continue
        if not milestone.predicate(before, after):
            problems.append(f"{milestone.name}: recorded state does not satisfy its predicate")
        outcome_attempts = [attempts[item] for item in outcome.get("attempt_ids", []) if item in attempts]
        for step in milestone.steps:
            # Condition steps can already be satisfied without sending another input.
            if step.kind not in ("capture", "aim_enemy", "heading") and not any(
                    a.get("label") == step.label for a in outcome_attempts):
                problems.append(f"{milestone.name}: required input {step.label!r} is not bound to this outcome")
        summary = outcome.get("telemetry", {}).get("state", {})
        for key in ("room", "position", "inventory", "acquired", "doors", "powered", "completed"):
            if summary.get(key) != after.get(key):
                problems.append(f"{milestone.name}: telemetry summary {key} conflicts with measured state")
    load = outcomes[expected_names.index("checkpoint-load")]
    saved_name = load["after"].get("checkpoint_file", "")
    sandbox = report["sandbox"]
    directory = (Path(sandbox["save_root"]) / "Godot" / "app_userdata"
                 / sandbox["app_name"] / sandbox["save_layout"])
    candidates = [p for p in directory.iterdir() if p.is_file() and p.name.endswith(".json")]
    newest = max(candidates, key=lambda p: p.name, default=None)
    if newest is None or newest.name != saved_name:
        problems.append("checkpoint-load: a later gameplay save superseded the intentional checkpoint")
        return problems
    raw = newest.read_bytes()
    saved = json.loads(raw)
    if hashlib.sha256(raw).hexdigest() != load["after"].get("checkpoint_sha256"):
        problems.append("checkpoint-load: recorded checkpoint sha256 does not match the saved bytes")
    for key in ("room", "inventory", "acquired", "doors", "powered", "completed",
                "health", "ammo", "storage"):
        if load["after"].get(key) != saved.get(key):
            problems.append(f"checkpoint-load: restored {key} differs from the intentional checkpoint")
    if math.dist(load["after"]["position"], saved["position"]) > 1e-4:
        problems.append("checkpoint-load: restored position differs from the intentional checkpoint")
    for key in ("yaw", "pitch"):
        if abs(load["after"][key] - saved[key]) > 1e-4:
            problems.append(f"checkpoint-load: restored {key} differs from the intentional checkpoint")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--executable", required=True, type=Path)
    parser.add_argument("--run-base", required=True, type=Path)
    parser.add_argument("--expected-package-sha256", required=True)
    parser.add_argument("--expected-executable-sha256", required=True)
    parser.add_argument("--expected-source-commit", required=True)
    parser.add_argument("--movie", action="store_true", help="Record gameplay.avi at a real-time 30 FPS cap")
    args = parser.parse_args()
    source = args.source.resolve()
    package = args.package.resolve()
    executable = args.executable.resolve()
    runner = PhysicalAcceptanceRunner(
        task_id="B-PROD-PHYSICAL-001", root=source, package=package, executable=executable,
        platform_factory=Win32Platform, run_base=args.run_base,
        expected_package_sha256=args.expected_package_sha256,
        expected_executable_sha256=args.expected_executable_sha256,
        expected_source_commit=args.expected_source_commit,
        argv=[str(executable), "--main-pack", str(package)],
        title="Blackwood House", window_timeout=30.0,
        save_layout="mansion-progression", checkpoint_layout="mansion-v1",
        rooms=ROOMS, required_door="signal_gate", live_telemetry=True, movie=args.movie,
        acceptance=verify_mansion_report)
    report = runner.run(route())
    summary = {"passed": report["passed"], "run": str(Path(report["sandbox"]["root"])),
               "outcomes": len(report["outcomes"]), "failures": report["failures"],
               "process_exit_code": report["process_exit_code"]}
    print(json.dumps(summary, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
