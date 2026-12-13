"""Blackwood House route-specific predicate and verifier regressions."""

import json
import math
from pathlib import Path
import tempfile
import unittest

from game.acceptance.capture import CapturePolicy
from game.acceptance.errors import TransitionError
from game.acceptance.focus import FocusGuard
from game.acceptance.input import InputSession
from game.acceptance.mansion_route import route, verify_mansion_report
from game.acceptance.milestones import Milestone, Step, run_milestone
from game.acceptance.report import AttemptLog, EvidenceLog
from game.acceptance.sandbox import create_run_sandbox
from game.acceptance.telemetry import LiveTelemetry
from game.acceptance.tests.fakes import FakePlatform, base_state


class MansionRouteTests(unittest.TestCase):
    def milestone(self, name):
        return next(item for item in route() if item.name == name)

    def run_dining(self, *, blocked=False, stale=False, pickup=True):
        # The failed run opened the doors at this off-center position.
        state = base_state(layout="mansion-v1", room="entrance",
                           position=[-2.6145, 0.0, -0.7083],
                           doors={"dining_double": True, "signal_gate": False})
        platform = FakePlatform()
        attempts, evidence = AttemptLog(), EvidenceLog()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sandbox = create_run_sandbox(Path(directory.name), task_id="B-PROD-PHYSICAL-001")
        live_dir = sandbox.save_root / "live-telemetry"
        live_dir.mkdir()
        options = dict(expected_layout="mansion-v1", rooms=frozenset({"entrance", "dining"}),
                       required_door="signal_gate")
        live = LiveTelemetry(sandbox, live_dir, **options)
        held = set()
        generation = 0

        def sample():
            nonlocal generation
            generation += 1
            path = live_dir / f"{generation:020d}-{'a' * 32}.json"
            path.write_text(json.dumps(state), encoding="utf-8")

        def sleep(seconds):
            x, y, z = state["position"]
            # The jamb blocks westward travel while outside the opening.
            if not blocked:
                if 0x41 in held and (x < -3.2 or abs(z) < 0.4):
                    x -= 3.0 * seconds
                if 0x44 in held:
                    x += 3.0 * seconds
                if 0x57 in held:
                    z -= 3.0 * seconds
                if 0x53 in held:
                    z += 3.0 * seconds
            state["position"] = [x, y, z]
            state["room"] = "dining" if x < -3.2 else "entrance"
            if not stale:
                sample()

        def key_effect(code, pressed):
            if pressed:
                held.add(code)
                if code == 0x45 and pickup:
                    x, _, z = state["position"]
                    if abs(x + 6.49) < 0.25 and abs(z - 2.0) < 0.25:
                        state["acquired"]["dining_fuse"] = True
                        state["inventory"]["fuse"] = 1
            else:
                held.discard(code)

        platform.key_effect = key_effect
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid}, sleeper=sleep)
        inputs = InputSession(platform, guard, attempts, sleeper=sleep)
        capture = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                                sandbox.evidence, "a" * 64, evidence)
        sample()
        self.addCleanup(self.assertEqual, held, set())
        self.dining_attempts = attempts.attempts
        return run_milestone(self.milestone("dining-fuse"), inputs, capture, live,
                             attempts, evidence, sleeper=sleep,
                             checkpoint_timeout=0 if stale else 2)

    def test_dining_recenters_before_crossing_and_collects_fuse(self):
        result = self.run_dining()
        self.assertTrue(result["pass"])
        self.assertEqual(result["after"]["room"], "dining")
        self.assertEqual(result["after"]["inventory"], {"fuse": 1})
        presses = [a for a in self.dining_attempts if a["kind"] == "hold_press"]
        self.assertEqual(presses[0]["keys"], [0x53])
        self.assertTrue(all(a["focus_verified"] for a in self.dining_attempts))
        self.assertEqual([a["key"] for a in self.dining_attempts if a["kind"] == "tap"],
                         [0x45])

    def test_dining_stops_when_fresh_telemetry_shows_no_progress(self):
        with self.assertRaisesRegex(TransitionError, "no progress") as failed:
            self.run_dining(blocked=True)
        self.assertFalse(failed.exception.outcome["pass"])
        self.assertEqual(failed.exception.outcome["after"]["room"], "entrance")
        presses = [a for a in self.dining_attempts if a["kind"] == "hold_press"]
        self.assertGreater(len(presses), 0)
        self.assertLessEqual(len(presses), 3)
        self.assertFalse(any(a.get("key") == 0x45 for a in self.dining_attempts))

    def test_dining_stops_when_live_telemetry_does_not_advance(self):
        with self.assertRaisesRegex(TransitionError, "no fresh live telemetry"):
            self.run_dining(stale=True)
        self.assertFalse(any(a.get("key") == 0x45 for a in self.dining_attempts))

    def test_positioning_does_not_replace_fuse_outcome_validation(self):
        with self.assertRaisesRegex(TransitionError, "expected transition did not occur") as failed:
            self.run_dining(pickup=False)
        self.assertEqual(failed.exception.outcome["after"]["room"], "dining")
        self.assertEqual(failed.exception.outcome["after"]["inventory"], {})

    def run_storage(self, *, blocked):
        state = base_state(layout="mansion-v1", room="dining",
                           position=[-6.53, 0.0, -3.40],
                           doors={"storage_door": False, "signal_gate": False})
        platform = FakePlatform()
        attempts, evidence = AttemptLog(), EvidenceLog()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sandbox = create_run_sandbox(Path(directory.name), task_id="B-PROD-PHYSICAL-001")
        live_dir = sandbox.save_root / "live-telemetry"
        live_dir.mkdir()
        live = LiveTelemetry(sandbox, live_dir, expected_layout="mansion-v1",
                             rooms=frozenset({"dining", "west_hall", "storage"}),
                             required_door="signal_gate")
        held = set()
        generation = 0

        def sample():
            nonlocal generation
            generation += 1
            path = live_dir / f"{generation:020d}-{'b' * 32}.json"
            path.write_text(json.dumps(state), encoding="utf-8")

        def sleep(seconds):
            x, y, z = state["position"]
            if 0x41 in held and not (blocked and x <= -10.10):
                x = max(-10.10 if blocked else -20.0, x - 3.0 * seconds)
            if 0x44 in held:
                x += 3.0 * seconds
            if 0x57 in held:
                z -= 3.0 * seconds
            if 0x53 in held:
                z += 3.0 * seconds
            state["position"] = [x, y, z]
            state["room"] = "storage" if x < -10.6 else ("west_hall" if z < -4.5 else "dining")
            sample()

        def key_effect(code, pressed):
            if pressed:
                held.add(code)
                if code == 0x45:
                    x, _, z = state["position"]
                    if (x + 10.5) ** 2 + (z + 7.0) ** 2 < 1.36 ** 2:
                        state["doors"]["storage_door"] = True
                    if (not blocked and state["doors"]["storage_door"]
                            and (x + 14.0) ** 2 + (z + 7.0) ** 2 < 1.36 ** 2):
                        state["acquired"]["storage_iron_key"] = True
                        state["inventory"]["iron_key"] = 1
            else:
                held.discard(code)

        platform.key_effect = key_effect
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid}, sleeper=sleep)
        inputs = InputSession(platform, guard, attempts, sleeper=sleep)
        capture = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                                sandbox.evidence, "a" * 64, evidence)
        sample()
        self.addCleanup(self.assertEqual, held, set())
        self.storage_attempts = attempts.attempts
        return run_milestone(self.milestone("storage-key"), inputs, capture, live,
                             attempts, evidence, sleeper=sleep)

    def test_storage_recenters_doorway_and_collects_key(self):
        result = self.run_storage(blocked=False)
        self.assertTrue(result["pass"])
        self.assertEqual(result["after"]["inventory"], {"iron_key": 1})

    def test_storage_blocked_doorway_stops_before_key_interaction(self):
        with self.assertRaisesRegex(TransitionError, "no progress") as failed:
            self.run_storage(blocked=True)
        self.assertFalse(failed.exception.outcome["pass"])
        taps = [a["key"] for a in self.storage_attempts if a["kind"] == "tap"]
        self.assertEqual(taps, [0x45])

    def test_visible_reason_milestones_use_live_telemetry(self):
        for name in ("inventory-full", "upper-locked"):
            with self.subTest(name=name):
                milestone = self.milestone(name)
                self.assertTrue(milestone.live)
                self.assertFalse(milestone.baseline)
                self.assertFalse(milestone.flush)

    def test_enemy_tracking_uses_physical_mouse_motion(self):
        state = base_state(layout="mansion-v1", room="west_hall",
                           position=[0.0, 0.0, 0.0], doors={"signal_gate": False})
        state.update({"yaw": 0.0, "pitch": 0.0, "aim": 0.0,
                      "camera_position": [100.0, 100.0, 100.0],
                      "camera_base": [0.10, 1.74, 0.20],
                      "enemy_position": [1.0, 0.0, -2.0]})
        platform = FakePlatform()
        attempts, evidence = AttemptLog(), EvidenceLog()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sandbox = create_run_sandbox(Path(directory.name), task_id="B-PROD-PHYSICAL-001")
        live_dir = sandbox.save_root / "live-telemetry"
        live_dir.mkdir()
        live = LiveTelemetry(sandbox, live_dir, expected_layout="mansion-v1",
                             rooms=frozenset({"west_hall"}), required_door="signal_gate")
        generation = 0
        moves = 0

        def sample():
            nonlocal generation
            generation += 1
            (live_dir / f"{generation:020d}-{'c' * 32}.json").write_text(
                json.dumps(state), encoding="utf-8")

        def mouse_effect(event):
            nonlocal moves
            if event[0] == "mouse_move":
                _, dx, dy, _ = event
                moves += 1
                if moves == 20 or moves > 20:
                    state["yaw"] = (state["yaw"] - dx * 0.0025 + math.pi) % (2.0 * math.pi) - math.pi
                    state["pitch"] -= dy * 0.0025
                sample()

        platform.hook = mouse_effect
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        inputs = InputSession(platform, guard, attempts)
        sample()
        milestone = Milestone("track", (Step("aim_enemy", None, "track steward"),),
                              lambda before, after: abs(after["yaw"] - math.atan2(-0.9, 2.2)) < 0.04,
                              "Physical mouse tracking aligns the offset camera with the steward",
                              baseline=False, flush=False, live=True)
        result = run_milestone(milestone, inputs, object(), live, attempts, evidence)
        self.assertTrue(result["pass"])
        self.assertTrue(any(a["kind"] == "mouse_move" for a in attempts.attempts))
        reset = Milestone("reset", (Step("heading", (0.0, 0.0), "reset heading"),),
                          lambda before, after: abs(after["yaw"]) < 0.035
                          and abs(after["pitch"]) < 0.035,
                          "Physical mouse restores the navigation heading",
                          baseline=False, flush=False, live=True)
        restored = run_milestone(reset, inputs, object(), live, attempts, evidence)
        self.assertTrue(restored["pass"])
        survey = Milestone("survey", (
            Step("survey", None, "survey west corridor"),
            Step("heading", (0.0, 0.0), "restore heading after survey"),
        ), lambda before, after: after["room"] == before["room"]
                          and after["position"] == before["position"]
                          and abs(after["yaw"]) < 0.035,
                          "A full physical camera survey preserves room and position",
                          baseline=False, flush=False, live=True)
        surveyed = run_milestone(survey, inputs, object(), live, attempts, evidence,
                                 sleeper=lambda _: sample())
        self.assertTrue(surveyed["pass"])
        self.assertEqual(len([a for a in attempts.attempts if a["kind"] == "mouse_move"
                              and a["label"] == "survey west corridor"]), 24)

    def test_safe_completion_requires_a_new_checkpoint(self):
        before = {"room": "landing", "completed": False, "powered": True,
                  "checkpoint_file": "relay.json", "checkpoint_sha256": "relay-sha"}
        after = {"room": "safe", "completed": True, "powered": True,
                 "checkpoint_file": "safe.json", "checkpoint_sha256": "safe-sha"}
        predicate = self.milestone("safe-complete").predicate
        self.assertTrue(predicate(before, after))
        self.assertFalse(predicate(before, dict(after, checkpoint_file="relay.json")))
        self.assertFalse(predicate(before, dict(after, checkpoint_sha256="relay-sha")))

    def test_checkpoint_restore_requires_revision_and_all_resources(self):
        before = {
            "room": "safe", "completed": True, "position": [5.696, 1.08, -12.464],
            "checkpoint_file": "00000000000000000001-save.json", "checkpoint_sha256": "abc",
            "inventory": {"study_emblem": 1}, "acquired": {"study_emblem": True},
            "doors": {"signal_gate": True}, "powered": True, "health": 100,
            "ammo": 7, "storage": {},
        }
        after = dict(before, position=[6.463, 1.08, -15.291])
        predicate = self.milestone("checkpoint-load").predicate
        self.assertTrue(predicate(before, after))
        self.assertFalse(predicate(before, dict(after, inventory={})))
        self.assertFalse(predicate(before, dict(after, checkpoint_sha256="different")))

    def test_pause_predicates_require_opposite_states(self):
        opened = self.milestone("pause-open").predicate
        resumed = self.milestone("pause-resume").predicate
        before = {"paused": False, "ui_mode": "none", "room": "safe", "position": [0, 0, 0]}
        paused = {"paused": True, "ui_mode": "pause", "room": "safe", "position": [0, 0, 0]}
        after = {"paused": False, "ui_mode": "none", "room": "safe", "position": [0, 0, 0]}
        self.assertTrue(opened(before, paused))
        self.assertFalse(opened(paused, paused))
        self.assertTrue(resumed(paused, after))
        self.assertFalse(resumed(before, after))

    def test_report_verifier_rejects_missing_or_reordered_routes(self):
        self.assertIn("mansion route mismatch", verify_mansion_report(
            {"outcomes": [], "process_exit_code": 0})[0])


if __name__ == "__main__":
    unittest.main()
