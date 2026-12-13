"""Milestones require measured transitions; reports reject fabricated success."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from game.acceptance.capture import CapturePolicy
from game.acceptance.errors import TransitionError
from game.acceptance.focus import FocusGuard
from game.acceptance.input import InputSession
from game.acceptance.milestones import Milestone, Step, reconstruction_route, run_milestone
from game.acceptance.report import AttemptLog, EvidenceLog, verify_report
from game.acceptance.sandbox import create_run_sandbox
from game.acceptance.telemetry import CheckpointTelemetry

from game.acceptance.tests.fakes import PNG_1X1, FakePlatform, base_state, write_checkpoint


def _fuse_collected(before, after):
    return bool(after and after.get("acquired", {}).get("fuse")
                and not (before and before.get("acquired", {}).get("fuse")))


class MilestoneTests(unittest.TestCase):
    def make(self, collect_on_e=True):
        holder = []
        cm = tempfile.TemporaryDirectory()
        holder.append(cm)
        temp = Path(cm.name)
        sandbox = create_run_sandbox(temp, task_id="B-ACCEPT-001")
        platform = FakePlatform()
        state = base_state()
        attempts, evidence = AttemptLog(), EvidenceLog()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        inputs = InputSession(platform, guard, attempts, sleeper=lambda _: None)
        capture = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                                sandbox.evidence, "a" * 64, evidence)

        def key_effect(code, pressed):
            if not pressed:
                return
            if code == 0x45 and collect_on_e:
                state["acquired"]["fuse"] = True
            if code == 0x74:
                write_checkpoint(sandbox, state)

        platform.key_effect = key_effect
        telemetry = CheckpointTelemetry(sandbox)
        return holder, sandbox, platform, attempts, evidence, inputs, capture, telemetry

    def milestone(self):
        return Milestone(
            name="pickup-ceramic-fuse",
            steps=(Step("tap", 0x45, label="E interact with fuse"),
                   Step("capture", "pickup.png", label="game-only evidence")),
            predicate=_fuse_collected,
            description="Fuse becomes acquired through physical E input",
        )

    def test_successful_transition_records_attempts_and_measured_outcome(self):
        holder, sandbox, platform, attempts, evidence, inputs, capture, telemetry = self.make()
        with holder[0]:
            outcome = run_milestone(self.milestone(), inputs, capture, telemetry,
                                    attempts, evidence, sleeper=lambda _: None)
            self.assertTrue(outcome["pass"])
            self.assertFalse(outcome["before"]["acquired"].get("fuse"))
            self.assertTrue(outcome["after"]["acquired"]["fuse"])
            self.assertEqual(len(outcome["attempt_ids"]), len(attempts.attempts))
            self.assertTrue(outcome["telemetry"]["sha256"])
            self.assertTrue(any(e["file"] == "pickup.png" for e in outcome["evidence"]))

    def test_live_milestone_does_not_write_baseline_or_flush(self):
        holder, sandbox, platform, attempts, evidence, inputs, capture, telemetry = self.make()
        with holder[0]:
            write_checkpoint(sandbox, base_state())
            platform.key_effect = lambda code, pressed: write_checkpoint(sandbox, base_state()) if pressed else None
            milestone = Milestone(
                "live-observation", (Step("tap", 0x45, "advance live sample"),
                                      Step("capture", "live.png", "live capture"),),
                lambda before, after: before == after, "Live state without a save",
                baseline=False, flush=False, live=True)
            outcome = run_milestone(milestone, inputs, capture, telemetry,
                                    attempts, evidence, sleeper=lambda _: None)
            self.assertTrue(outcome["pass"])
            self.assertNotEqual(outcome["before_path"], outcome["telemetry"]["path"])
            self.assertFalse(any(a["label"].startswith("F5") for a in attempts.attempts))

    def test_missing_transition_fails_instead_of_trusting_action_labels(self):
        holder, sandbox, platform, attempts, evidence, inputs, capture, telemetry = self.make(
            collect_on_e=False)
        with holder[0]:
            # The attempt log still says "E interact with fuse"; state never changes.
            with self.assertRaises(TransitionError) as ctx:
                run_milestone(self.milestone(), inputs, capture, telemetry,
                              attempts, evidence, sleeper=lambda _: None)
            outcome = ctx.exception.outcome
            self.assertFalse(outcome["pass"])
            self.assertFalse(outcome["after"]["acquired"].get("fuse"))
            self.assertIn("pickup-ceramic-fuse", str(ctx.exception))
            self.assertEqual(inputs.held_keys, set())

    def test_no_checkpoint_after_flush_is_a_failed_transition(self):
        holder, sandbox, platform, attempts, evidence, inputs, capture, telemetry = self.make()
        with holder[0]:
            platform.key_effect = lambda code, pressed: None
            with self.assertRaises(TransitionError):
                run_milestone(self.milestone(), inputs, capture, telemetry,
                              attempts, evidence, sleeper=lambda _: None,
                              checkpoint_timeout=0.0)

    def test_same_checkpoint_cannot_satisfy_a_milestone_without_flush(self):
        holder, sandbox, _, attempts, evidence, inputs, capture, telemetry = self.make()
        with holder[0]:
            write_checkpoint(sandbox, base_state())
            milestone = replace(self.milestone(), flush=False, predicate=lambda *_: True)
            with self.assertRaises(TransitionError):
                run_milestone(milestone, inputs, capture, telemetry, attempts, evidence,
                              checkpoint_timeout=0)

    def test_reconstruction_route_reads_real_pickup_identifier(self):
        route = {milestone.name: milestone for milestone in reconstruction_route()}
        self.assertTrue(route["fuse-acquired"].predicate(
            base_state(), base_state(acquired={"west_fuse": True}, inventory={"fuse": 1})))

    def test_reconstruction_start_does_not_reset_player(self):
        start = reconstruction_route()[0]
        self.assertFalse(any(step.kind == "tap" and step.value == 0x52 for step in start.steps))

    def test_baseline_is_measured_again_when_a_checkpoint_already_exists(self):
        holder, sandbox, _, attempts, evidence, inputs, capture, telemetry = self.make()
        with holder[0]:
            stale = write_checkpoint(sandbox, base_state(room="east"))
            outcome = run_milestone(self.milestone(), inputs, capture, telemetry,
                                    attempts, evidence, sleeper=lambda _: None)
            self.assertNotEqual(outcome["before_path"], str(stale))
            self.assertEqual(outcome["before"]["room"], "west")

    def test_failed_predicate_releases_a_held_mouse_button(self):
        holder, _, _, attempts, evidence, inputs, capture, telemetry = self.make(False)
        with holder[0]:
            milestone = self.milestone()
            milestone = replace(milestone, steps=(Step("mouse_button", "right", "aim", dx=1),))
            with self.assertRaises(TransitionError):
                run_milestone(milestone, inputs, capture, telemetry, attempts, evidence,
                              sleeper=lambda _: None)
            self.assertEqual(inputs.held_mouse, set())


class ReportVerificationTests(unittest.TestCase):
    def valid_report(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sandbox = create_run_sandbox(Path(directory.name))
        before, after = base_state(), base_state(acquired={"fuse": True})
        before_path = write_checkpoint(sandbox, before)
        after_path = write_checkpoint(sandbox, after)
        image = sandbox.evidence / "pickup.png"
        image.write_bytes(PNG_1X1)
        return {
            "task_id": "B-ACCEPT-001",
            "status": "passed",
            "passed": True,
            "provenance": {"package_sha256": "a" * 64, "executable_sha256": "b" * 64,
                           "source_commit": "c" * 40},
            "sandbox": sandbox.as_dict(),
            "window": {"hwnd": 12, "owner_pid": 13},
            "attempts": [{"id": "a-0001", "kind": "tap", "focus_verified": True,
                          "label": "E interact"}],
            "outcomes": [{
                "name": "pickup-ceramic-fuse", "pass": True,
                "before": before, "after": after, "before_path": str(before_path),
                "before_sha256": sha256(before_path.read_bytes()).hexdigest(),
                "after_sha256": sha256(after_path.read_bytes()).hexdigest(),
                "attempt_ids": ["a-0001"],
                "telemetry": {"path": str(after_path),
                              "sha256": sha256(after_path.read_bytes()).hexdigest(),
                              "save_root": str(sandbox.save_root), "available": True},
                "evidence": [{"file": "pickup.png", "full_desktop": False,
                              "capture_method": "game_window_client", "focus_verified": True,
                              "hwnd": 12, "owner_pid": 13, "build_sha256": "a" * 64,
                              "path": str(image), "sha256": sha256(PNG_1X1).hexdigest()}],
            }],
            "failures": [],
            "summary": {"attempts_count": 1, "outcomes_count": 1, "passed": True},
        }

    def test_valid_report_has_no_problems(self):
        self.assertEqual(verify_report(self.valid_report()), [])

    def test_action_labels_alone_are_not_a_successful_outcome(self):
        report = self.valid_report()
        report["attempts"] = [{"id": f"a-{i:04d}", "kind": "tap",
                               "focus_verified": True,
                               "label": label} for i, label in enumerate((
            "E collect ceramic fuse", "E install ceramic fuse", "E open partition door",
            "W through partition doorway"), 1)]
        report["outcomes"] = []
        problems = verify_report(report)
        self.assertTrue(any("outcome" in p.lower() for p in problems))

    def test_forged_outcome_without_telemetry_is_rejected(self):
        report = self.valid_report()
        report["outcomes"][0]["telemetry"] = {}
        report["outcomes"][0]["attempt_ids"] = []
        problems = verify_report(report)
        self.assertTrue(any("telemetry" in p.lower() for p in problems))
        self.assertTrue(any("attempt" in p.lower() for p in problems))

    def test_summary_cannot_override_a_failed_outcome(self):
        report = self.valid_report()
        report["outcomes"][0]["pass"] = False
        report["summary"]["passed"] = True
        report["passed"] = True
        problems = verify_report(report)
        self.assertTrue(any("outcome" in p.lower() for p in problems))
        self.assertTrue(any("summary" in p.lower() for p in problems))

    def test_desktop_capture_is_rejected_as_evidence(self):
        report = self.valid_report()
        report["outcomes"][0]["evidence"][0]["full_desktop"] = True
        self.assertTrue(any("desktop" in p.lower() for p in verify_report(report)))

    def test_attempt_claiming_a_pass_is_rejected(self):
        report = self.valid_report()
        report["attempts"][0]["pass"] = True
        self.assertTrue(any("attempt" in p.lower() for p in verify_report(report)))

    def test_missing_provenance_or_fresh_sandbox_is_rejected(self):
        report = self.valid_report()
        report["provenance"] = {}
        report["sandbox"]["fresh"] = False
        problems = verify_report(report)
        self.assertTrue(any("provenance" in p.lower() for p in problems))
        self.assertTrue(any("sandbox" in p.lower() for p in problems))

    def test_recorded_failure_is_never_accepted(self):
        report = self.valid_report()
        report["failures"] = [{"type": "TransitionError", "message": "missing transition"}]
        self.assertTrue(any("failure" in p.lower() for p in verify_report(report)))

    def test_malformed_report_returns_rejection_instead_of_raising(self):
        for field, value in (("provenance", "bad"), ("outcomes", [False]),
                             ("attempts", [{"id": []}]), ("failures", "bad")):
            with self.subTest(field=field):
                report = self.valid_report()
                report[field] = value
                self.assertTrue(verify_report(report))

    def test_report_rejects_unfocused_capture_and_foreign_checkpoint(self):
        report = self.valid_report()
        report["outcomes"][0]["evidence"][0]["focus_verified"] = False
        report["outcomes"][0]["telemetry"]["path"] = "C:/another-run/checkpoint.json"
        problems = verify_report(report)
        self.assertTrue(any("focus" in problem for problem in problems))
        self.assertTrue(any("checkpoint" in problem for problem in problems))

    def test_report_rejects_checkpoint_whose_bytes_no_longer_match(self):
        report = self.valid_report()
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / f"{2:020d}-{'d' * 32}.json"
            checkpoint.write_text('{}', encoding='utf-8')
            report["sandbox"]["save_root"] = directory
            report["outcomes"][0]["telemetry"].update(path=str(checkpoint), save_root=directory)
            self.assertTrue(any("sha256" in problem for problem in verify_report(report)))

    def test_report_rejects_changed_snapshot_and_capture_bytes(self):
        report = self.valid_report()
        outcome = report["outcomes"][0]
        outcome["after"] = base_state(powered=True)
        Path(outcome["evidence"][0]["path"]).write_bytes(b"changed")
        problems = verify_report(report)
        self.assertTrue(any("checkpoint state" in problem for problem in problems))
        self.assertTrue(any("capture sha256" in problem for problem in problems))

    def test_report_rejects_invalid_or_conflicting_verdict_fields(self):
        for field, value in (("passed", 1), ("status", "failed"), ("summary", {"pass": "yes"})):
            with self.subTest(field=field):
                report = self.valid_report()
                report[field] = value
                self.assertTrue(verify_report(report))


if __name__ == "__main__":
    unittest.main()

