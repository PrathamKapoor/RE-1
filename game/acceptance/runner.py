"""Orchestrate one physical-input acceptance run and fail closed on any defect."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable, Optional, Sequence

from .capture import CapturePolicy
from .errors import AcceptanceError, IntegrityError, OwnershipError, TransitionError
from .focus import FocusGuard
from .input import InputSession
from .milestones import run_milestone
from .provenance import verify_build
from .report import AttemptLog, EvidenceLog, finalise, utc_now
from .sandbox import CHECKPOINT_LAYOUT, SAVE_LAYOUT, create_run_sandbox
from .telemetry import CheckpointTelemetry, LiveTelemetry
from .window import find_owned_window

TITLE = "Relay Annex"
RECONSTRUCTION_SCENE = "res://reconstruction_progression.tscn"


class PhysicalAcceptanceRunner:
    """One run: pinned build, fresh save, owned window, measured transitions.

    The harness never injects game state. It only sends physical OS input and
    reads checkpoints the game wrote after an F5 key press.
    """

    def __init__(self, *, task_id: str, root: Path, package: Path, executable: Path,
                 platform_factory: Callable, run_base: Path,
                 expected_package_sha256: Optional[str] = None,
                 expected_executable_sha256: Optional[str] = None,
                 expected_source_commit: Optional[str] = None,
                 argv: Optional[Sequence[str]] = None,
                 engine_capture: Optional[Callable] = None,
                 sleeper: Callable[[float], None] = time.sleep,
                 title: str = TITLE, window_timeout: float = 20.0,
                 save_layout: str = SAVE_LAYOUT, checkpoint_layout: str = CHECKPOINT_LAYOUT,
                 rooms: Optional[frozenset[str]] = None, required_door: str = "partition",
                 live_telemetry: bool = False, movie: bool = False,
                 acceptance: Optional[Callable[[dict], list[str]]] = None):
        self.task_id = task_id
        self.root = Path(root).resolve()
        self.package = Path(package).resolve()
        self.executable = Path(executable).resolve()
        self.platform_factory = platform_factory
        self.run_base = Path(run_base).resolve()
        self.expected_package_sha256 = expected_package_sha256
        self.expected_executable_sha256 = expected_executable_sha256
        self.expected_source_commit = expected_source_commit
        self.argv = list(argv) if argv is not None else [
            str(self.executable), "--main-pack", str(self.package)]
        self.engine_capture = engine_capture
        self.sleeper = sleeper
        self.title = title
        self.window_timeout = window_timeout
        self.save_layout = save_layout
        self.checkpoint_layout = checkpoint_layout
        self.rooms = rooms or frozenset({"west", "east"})
        self.required_door = required_door
        self.live_telemetry = live_telemetry
        self.movie = movie
        self.acceptance = acceptance
        self.reports: list[dict] = []

    def run(self, milestones, *, expected_package_sha256=None,
            expected_executable_sha256=None, expected_source_commit=None) -> dict:
        """Return a report whose ``passed`` flag is gated by measured evidence."""
        pins = tuple(override if override is not None else default for override, default in (
            (expected_package_sha256, self.expected_package_sha256),
            (expected_executable_sha256, self.expected_executable_sha256),
            (expected_source_commit, self.expected_source_commit),
        ))
        if not all(pins):
            raise IntegrityError("physical acceptance requires expected package, executable and source pins")
        argv = list(self.argv)
        suffix = argv[3:]
        automated = suffix in (["--", "--automated"], ["--", "--physical-acceptance"])
        if (argv[:3] != [str(self.executable), "--main-pack", str(self.package)]
                or (suffix and not automated and (len(suffix) != 4
                    or suffix[:3] != [RECONSTRUCTION_SCENE, "--", "--reconstruction"]
                    or not Path(suffix[3]).is_absolute()))):
            raise IntegrityError("launch argv must select the pinned executable and package")
        provenance = verify_build(
            self.root, self.package, self.executable,
            expected_package_sha256=pins[0], expected_executable_sha256=pins[1],
            expected_source_commit=pins[2],
        )
        sandbox = create_run_sandbox(self.run_base, self.task_id)
        sandbox.app_name = self.title
        sandbox.save_layout = self.save_layout
        if self.movie:
            argv.extend(["--write-movie", str(sandbox.evidence / "gameplay.avi"),
                         "--fixed-fps", "30", "--max-fps", "30"])
            if "--" not in argv[3:]:
                argv.append("--")
            argv.append("--movie-fixed-timing")
        if self.live_telemetry:
            if "--" not in argv[3:]:
                argv.append("--")
            argv.extend(["--acceptance-telemetry", str(sandbox.save_root / "live-telemetry")])
        attempts = AttemptLog()
        evidence = EvidenceLog()
        report = {
            "task_id": self.task_id,
            "method": "physical_os_input_with_read_only_checkpoint_telemetry",
            "started_at": utc_now(),
            "provenance": provenance.as_dict(),
            "sandbox": sandbox.as_dict(),
            "launch_argv": argv,
            "attempts": attempts.attempts,
            "outcomes": [],
            "evidence": evidence.records,
            "failures": [],
            "focus_recoveries": [],
            "input_releases": [],
            "notes": [
                "Godot-injected events and physical OS input are different evidence levels; "
                "this run uses only physical OS input.",
                "No teleport, item grant, door unlock or progression flag is set by the harness.",
            ],
        }
        window = None
        platform = None
        process = None
        inputs = None
        guard = None
        capture = None

        def record_failure(exc, stage):
            report["failures"].append({"type": type(exc).__name__, "stage": stage,
                                       "message": str(exc)})

        try:
            platform = self.platform_factory()
            platform.set_dpi_awareness()
            console = sandbox.evidence / "game-console.log"
            process = platform.create_process(argv, str(self.executable.parent),
                                              sandbox.env, str(console))
            report["process_id"] = process.pid
            deadline = time.monotonic() + self.window_timeout
            while window is None and time.monotonic() < deadline:
                if process.poll() is not None:
                    raise AcceptanceError(
                        f"game exited before window creation: {process.returncode}")
                try:
                    window = find_owned_window(platform, process.pid, self.title)
                except OwnershipError:
                    window = None
                    self.sleeper(0.1)
            if window is None:
                raise AcceptanceError("no owned game window appeared before timeout")
            report["window"] = {"hwnd": window.hwnd, "title": window.title,
                                "owner_pid": window.pid}
            guard = FocusGuard(platform, window.hwnd, {window.pid}, sleeper=self.sleeper)
            inputs = InputSession(platform, guard, attempts, sleeper=self.sleeper)
            capture = CapturePolicy(platform, guard, window.hwnd, window.pid,
                                    sandbox.evidence, provenance.package_sha256,
                                    evidence, engine_capture=self.engine_capture,
                                    settle_seconds=0.12, sleeper=self.sleeper)
            platform.show_window(window.hwnd)
            platform.bring_to_front(window.hwnd)
            if not platform.set_foreground(window.hwnd) and not guard.recover("initial foreground"):
                raise AcceptanceError("could not set the owned game window foreground")
            guard.require("initial focus before entry screenshot")
            capture.capture("00-entry.png")
            telemetry = CheckpointTelemetry(sandbox, expected_layout=self.checkpoint_layout,
                                            rooms=self.rooms, required_door=self.required_door)
            live = LiveTelemetry(sandbox, sandbox.save_root / "live-telemetry",
                                 expected_layout=self.checkpoint_layout, rooms=self.rooms,
                                 required_door=self.required_door) if self.live_telemetry else None
            for milestone in milestones:
                try:
                    selected = live if milestone.live else telemetry
                    if selected is None:
                        raise AcceptanceError(f"{milestone.name}: live telemetry is not configured")
                    outcome = run_milestone(milestone, inputs, capture, selected,
                                            attempts, evidence, sleeper=self.sleeper)
                    report["outcomes"].append(outcome)
                except TransitionError as exc:
                    if exc.outcome:
                        report["outcomes"].append(exc.outcome)
                    raise
        except BaseException as exc:
            record_failure(exc, "run")
            if inputs is not None:
                try:
                    inputs.release_all("runner failure before capture")
                except Exception as release_error:
                    record_failure(release_error, "release")
            if capture is not None:
                try:
                    capture.capture_failure("failure.png", str(exc))
                except Exception as capture_error:
                    record_failure(capture_error, "failure capture")
            if not isinstance(exc, Exception):
                raise
        finally:
            if inputs is not None:
                try:
                    inputs.release_all("runner finally")
                except Exception as exc:
                    record_failure(exc, "release")
                report["input_releases"] = list(inputs.releases)
            if guard is not None:
                report["focus_recoveries"] = list(guard.recoveries)
            if platform is not None:
                report["focus_activation_fallbacks"] = getattr(platform, "focus_fallbacks", 0)
            if process is not None:
                try:
                    if process.poll() is None and window is not None:
                        owners = {w.pid for w in platform.enum_windows() if w.hwnd == window.hwnd}
                        if (owners == {window.pid} and window.pid in
                                {process.pid, *platform.descendant_pids(process.pid)}):
                            platform.post_wm_close(window.hwnd)
                            process.wait(timeout=8)
                except Exception as exc:
                    record_failure(exc, "close window")
                try:
                    if process.poll() is None:
                        platform.terminate_process(process)
                    exit_code = process.wait(timeout=8)
                    if exit_code != 0:
                        record_failure(AcceptanceError(f"game process exited with {exit_code}"), "reap")
                except Exception as exc:
                    record_failure(exc, "reap")
            report["ended_at"] = utc_now()
            report["process_exit_code"] = process.returncode if process else None
            performance_path = sandbox.save_root / "live-telemetry" / "performance.json"
            if self.live_telemetry and performance_path.is_file():
                try:
                    raw_performance = performance_path.read_bytes()
                    report["performance"] = {
                        **json.loads(raw_performance.decode("utf-8")),
                        "path": str(performance_path),
                        "sha256": hashlib.sha256(raw_performance).hexdigest(),
                    }
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    record_failure(exc, "performance")
            finalise(report)
            if self.acceptance is not None:
                problems = self.acceptance(report)
                if problems:
                    report["summary"].setdefault("verification_problems", []).extend(problems)
                    report["summary"]["pass"] = False
                    report["summary"]["passed"] = False
                    report["passed"] = False
                    report["status"] = "failed"
            (sandbox.evidence / "report.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            self.reports.append(report)
        return report
