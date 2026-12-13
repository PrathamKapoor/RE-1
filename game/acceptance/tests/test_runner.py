"""Runner end-to-end: passing reports, failing evidence, and owned cleanup."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from game.acceptance.errors import IntegrityError
from game.acceptance.milestones import Milestone, Step
from game.acceptance.provenance import verify_build
from game.acceptance.runner import PhysicalAcceptanceRunner
from game.acceptance.sandbox import create_run_sandbox

from game.acceptance.tests.fakes import FakePlatform, base_state, write_launched_checkpoint

ROOT = Path(__file__).resolve().parents[3]


def fuse_milestone(collect: bool):
    return Milestone(
        name="fuse",
        steps=(Step("tap", 0x45, label="E fuse"),
               Step("capture", "fuse.png", label="game-only")),
        predicate=(lambda before, after: bool(after and after.get("acquired", {}).get("fuse"))),
        description="Fuse acquired",
        collect_on_e=collect,
    )


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.package = self.base / "Reconstruction.pck"
        self.executable = self.base / "Godot.exe"
        self.package.write_bytes(b"pack-bytes")
        self.executable.write_bytes(b"exe-bytes")
        self.provenance = verify_build(self.base, self.package, self.executable,
                                       source_root=ROOT)

    def tearDown(self):
        self.temp.cleanup()

    def runner(self, platform):
        return PhysicalAcceptanceRunner(
            task_id="B-ACCEPT-001",
            root=ROOT,
            package=self.package,
            executable=self.executable,
            expected_package_sha256=self.provenance.package_sha256,
            expected_executable_sha256=self.provenance.executable_sha256,
            expected_source_commit=self.provenance.source_commit,
            platform_factory=lambda: platform,
            run_base=self.base / "runs",
            sleeper=lambda _: None,
        )

    def test_passing_run_records_real_transition_and_closes_only_owned_process(self):
        platform = FakePlatform()
        state = base_state()

        def key_effect(code, pressed):
            if pressed and code == 0x45:
                state["acquired"]["fuse"] = True
            if pressed and code == 0x74:
                write_launched_checkpoint(platform, state)

        platform.key_effect = key_effect
        report = self.runner(platform).run([fuse_milestone(True)])
        self.assertTrue(report["passed"], json.dumps(report, indent=2)[:2000])
        self.assertTrue(report["outcomes"][0]["pass"])
        self.assertEqual(platform.closed_windows, [platform.hwnd])
        self.assertEqual(platform.process.returncode, 0)
        self.assertEqual(platform.foreground, platform.hwnd)
        self.assertTrue((Path(report["sandbox"]["evidence"]) / "report.json").is_file())
        self.assertEqual(report["provenance"]["source_commit"], self.provenance.source_commit)

    def test_movie_mode_writes_into_the_owned_run_at_real_time_cap(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        runner.movie = True
        report = runner.run([])
        argv = report["launch_argv"]
        movie = Path(argv[argv.index("--write-movie") + 1])
        self.assertEqual(movie.parent, Path(report["sandbox"]["evidence"]))
        self.assertEqual(movie.suffix, ".avi")
        self.assertEqual(argv[argv.index("--fixed-fps") + 1], "60")
        self.assertEqual(argv[argv.index("--max-fps") + 1], "60")

    def test_wall_clock_performance_is_attached_to_the_same_run(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        runner.live_telemetry = True

        def write_performance(event):
            if event[0] != "wm_close":
                return
            argv = platform.last_launch["argv"]
            directory = Path(argv[argv.index("--acceptance-telemetry") + 1])
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "performance.json").write_text(json.dumps({
                "average_fps": 58.5, "frame_time_p95_ms": 20.1,
                "frame_time_p99_ms": 31.2, "movie_fixed_simulation": False,
            }), encoding="utf-8")

        platform.hook = write_performance
        report = runner.run([])
        self.assertEqual(report["performance"]["average_fps"], 58.5)
        self.assertEqual(report["performance"]["frame_time_p99_ms"], 31.2)
        self.assertEqual(len(report["performance"]["sha256"]), 64)

    def test_initial_transient_focus_failure_uses_bounded_recovery(self):
        platform = FakePlatform()
        state = base_state()
        original = platform.set_foreground
        attempts = {"count": 0}

        def transient(hwnd):
            attempts["count"] += 1
            if attempts["count"] == 1:
                platform.foreground = None
                return False
            return original(hwnd)

        platform.set_foreground = transient

        def key_effect(code, pressed):
            if pressed and code == 0x45:
                state["acquired"]["fuse"] = True
            if pressed and code == 0x74:
                write_launched_checkpoint(platform, state)

        platform.key_effect = key_effect
        report = self.runner(platform).run([fuse_milestone(True)])
        self.assertTrue(report["passed"], json.dumps(report, indent=2)[:2000])
        self.assertGreaterEqual(attempts["count"], 2)
        self.assertTrue(any(item["restored"] for item in report["focus_recoveries"]))

    def test_failed_run_preserves_evidence_without_desktop_capture(self):
        platform = FakePlatform()

        def key_effect(code, pressed):
            if pressed and code == 0x74:
                write_launched_checkpoint(platform, base_state())

        platform.key_effect = key_effect
        report = self.runner(platform).run([fuse_milestone(True)])
        self.assertFalse(report["passed"])
        self.assertTrue(report["failures"])
        self.assertEqual(report["outcomes"][0]["pass"], False)
        self.assertEqual(platform.grabbed[-1], (platform.hwnd, platform.client_bounds))
        evidence_dir = Path(report["sandbox"]["evidence"])
        self.assertTrue((evidence_dir / "report.json").is_file())
        self.assertTrue((evidence_dir / "fuse.png").is_file())
        report_on_disk = json.loads((evidence_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report_on_disk["status"], "failed")
        self.assertTrue(all(not e.get("full_desktop", False)
                            for e in report_on_disk["evidence"]))

    def test_failed_provenance_prevents_any_game_launch(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        with self.assertRaises(IntegrityError):
            runner.run([fuse_milestone(True)], expected_package_sha256="0" * 64)
        self.assertEqual(platform.events_of("launch"), [])

    def test_reused_save_directory_is_impossible_between_runs(self):
        first = create_run_sandbox(self.base / "runs", "B-ACCEPT-001")
        second = create_run_sandbox(self.base / "runs", "B-ACCEPT-001")
        self.assertNotEqual(first.save_root, second.save_root)
        self.assertNotEqual(first.run_id, second.run_id)
        self.assertEqual(hashlib.sha256(b"pack-bytes").hexdigest(),
                         self.provenance.package_sha256)

    def test_missing_pin_prevents_launch(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        runner.expected_executable_sha256 = None
        with self.assertRaises(IntegrityError):
            runner.run([])
        self.assertEqual(platform.events_of("launch"), [])

    def test_alternate_argv_cannot_run_an_unpinned_executable(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        runner.argv[0] = str(self.base / "different.exe")
        with self.assertRaises(IntegrityError):
            runner.run([])
        self.assertEqual(platform.events_of("launch"), [])

    def test_interrupt_after_passing_outcome_records_failure_and_closes(self):
        platform = FakePlatform()
        state = base_state()

        def key_effect(code, pressed):
            if pressed and code == 0x45:
                state["acquired"]["fuse"] = True
            if pressed and code == 0x74:
                write_launched_checkpoint(platform, state)

        def interrupted_route():
            yield fuse_milestone(True)
            raise KeyboardInterrupt

        platform.key_effect = key_effect
        runner = self.runner(platform)
        with self.assertRaises(KeyboardInterrupt):
            runner.run(interrupted_route())
        self.assertFalse(runner.reports[-1]["passed"])
        self.assertEqual(runner.reports[-1]["failures"][0]["type"], "KeyboardInterrupt")
        self.assertEqual(platform.closed_windows, [platform.hwnd])

    def test_cleanup_error_is_recorded_and_owned_process_is_reaped(self):
        platform = FakePlatform()

        def fail_close(event):
            if event[0] == "wm_close":
                raise OSError("failed close")

        platform.hook = fail_close
        report = self.runner(platform).run([])
        self.assertFalse(report["passed"])
        self.assertTrue(any("failed close" in f["message"] for f in report["failures"]))
        self.assertTrue(platform.process.terminated)
        self.assertTrue(platform.process.waited)


if __name__ == "__main__":
    unittest.main()

