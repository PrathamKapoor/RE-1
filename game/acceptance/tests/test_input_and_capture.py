"""Physical input and external capture must be focus-gated and game-only."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from game.acceptance.capture import CapturePolicy
from game.acceptance.errors import CaptureError, FocusLost, InputError
from game.acceptance.focus import FocusGuard
from game.acceptance.input import InputSession
from game.acceptance.report import AttemptLog, EvidenceLog

from game.acceptance.tests.fakes import FakePlatform


def assert_focus_checked_before(platform, kinds):
    events = platform.events
    for index, event in enumerate(events):
        if event[0] not in kinds:
            continue
        checks = [e for e in events[:index] if e[0] == "foreground"]
        assert checks and checks[-1][1] == platform.hwnd, (
            f"no verified foreground check before {event!r}; checks={checks}")


class InputTests(unittest.TestCase):
    def make(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        log = AttemptLog()
        session = InputSession(platform, guard, log, sleeper=lambda _: None)
        return platform, guard, log, session

    def test_focus_is_verified_before_every_physical_input(self):
        platform, _, log, session = self.make()
        session.tap(0x45, label="E interact")
        session.hold([0x57, 0x10], 1.5, label="Shift+W run")
        session.mouse_button("right", True, label="RMB aim")
        session.mouse_button("left", True, label="LMB fire")
        session.mouse_move(120, 20, label="look")
        session.mouse_button("left", False, label="LMB release")
        session.mouse_button("right", False, label="RMB release")
        assert_focus_checked_before(platform, {"key", "mouse_button", "mouse_move"})
        self.assertEqual(len(log.attempts), 8)
        self.assertTrue(all(a["focus_verified"] for a in log.attempts))
        self.assertFalse(any("pass" in a for a in log.attempts))

    def test_focus_loss_during_hold_releases_all_and_fails(self):
        platform, _, log, session = self.make()

        def lose_focus(event):
            if event[0] == "key" and event[1] == 0x10 and event[2] is True:
                platform.foreground = 424242

        platform.hook = lose_focus
        with self.assertRaises(FocusLost):
            session.hold([0x57, 0x10], 2.0, label="Shift+W run")
        key_events = platform.events_of("key")
        self.assertTrue(any(e[1] == 0x57 and e[2] is False for e in key_events))
        self.assertTrue(any(e[1] == 0x10 and e[2] is False for e in key_events))
        self.assertEqual(session.held_keys, set())
        self.assertTrue(session.releases)
        self.assertTrue(all(r["reason"] for r in session.releases))

    def test_release_all_on_failure_covers_mouse_buttons(self):
        platform, _, _, session = self.make()
        session.mouse_button("right", True, label="RMB aim")
        session.mouse_button("left", True, label="LMB fire")
        session.release_all(reason="simulated failure")
        self.assertEqual(session.held_mouse, set())
        ups = [e for e in platform.events_of("mouse_button") if e[2] is False]
        self.assertEqual(len(ups), 2)
        self.assertEqual({r["input"] for r in session.releases},
                         {"mouse:right", "mouse:left"})

    def test_held_keys_are_tracked_and_release_is_idempotent(self):
        platform, _, _, session = self.make()
        def interrupted(_):
            self.assertEqual(session.held_keys, {0x57})
            raise KeyboardInterrupt

        session.sleeper = interrupted
        with self.assertRaises(KeyboardInterrupt):
            session.hold([0x57], 0.1, label="W")
        session.release_all(reason="first")
        session.release_all(reason="second")
        self.assertEqual(session.held_keys, set())
        self.assertEqual(len([r for r in session.releases if r["input"] == "key:87"]), 1)

    def test_partial_delivery_is_released_and_other_releases_are_attempted(self):
        platform, _, _, session = self.make()
        session.mouse_button("right", True, "aim")

        def fail_delivery(event):
            if event[0] == "key":
                raise OSError("driver failed")

        platform.hook = fail_delivery
        with self.assertRaises(InputError):
            session.tap(0x57, "move")
        self.assertIn(0x57, session.held_keys)
        self.assertEqual(session.held_mouse, set())
        self.assertTrue(any(not event[2] for event in platform.events_of("key")))
        platform.hook = None
        session.release_all("retry")
        self.assertEqual(session.held_keys, set())


class CaptureTests(unittest.TestCase):
    def make(self, directory, engine_capture=None):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        evidence = EvidenceLog()
        policy = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                               Path(directory), "a" * 64, evidence,
                               engine_capture=engine_capture)
        return platform, guard, evidence, policy

    def test_capture_is_game_client_only_and_focus_verified(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as name:
            platform, _, _, policy = self.make(name)
            record = policy.capture("01-entry.png")
            assert_focus_checked_before(platform, {"grab"})
            self.assertEqual(platform.grabbed, [(platform.hwnd, platform.client_bounds)])
            self.assertEqual(record["bounds_px"], list(platform.client_bounds))
            self.assertFalse(record["full_desktop"])
            self.assertEqual(record["capture_method"], "game_window_client")
            self.assertTrue((Path(name) / "01-entry.png").is_file())
            self.assertEqual(record["build_sha256"], "a" * 64)
            self.assertTrue(record["focus_verified"])

    def test_capture_allows_the_game_to_redraw_before_reading_pixels(self):
        with tempfile.TemporaryDirectory() as name:
            platform, _, _, policy = self.make(name)
            policy.settle_seconds = 0.12
            sleeps = []
            policy.sleeper = sleeps.append
            policy.capture("item-inspection.png")
            self.assertEqual(sleeps, [0.12])
            self.assertEqual(platform.grabbed, [(platform.hwnd, platform.client_bounds)])

    def test_engine_capture_is_preferred_over_desktop_grab(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as name:
            platform = FakePlatform()
            guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
            evidence = EvidenceLog()
            policy = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                                   Path(name), "b" * 64, evidence,
                                   engine_capture=platform.engine_grab)
            record = policy.capture("engine.png")
            self.assertEqual(record["capture_method"], "engine")
            self.assertEqual(platform.grabbed, [])
            self.assertEqual(platform.engine_captures,
                             [("engine.png", platform.client_bounds)])
            self.assertTrue((Path(name) / "engine.png").is_file())

    def test_failure_capture_with_lost_focus_writes_marker_not_desktop_image(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as name:
            platform = FakePlatform()
            guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
            evidence = EvidenceLog()
            policy = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                                   Path(name), "c" * 64, evidence)
            platform.foreground = 999999
            record = policy.capture_failure("failure.png", "focus lost before capture")
            self.assertTrue(record["skipped"])
            self.assertEqual(record["reason"], "focus lost before capture")
            self.assertFalse((Path(name) / "failure.png").exists())
            self.assertEqual(platform.grabbed, [])
            self.assertEqual(sorted(p.name for p in Path(name).iterdir()),
                             ["failure.json"])
            written = json.loads((Path(name) / "failure.json").read_text(encoding="utf-8"))
            self.assertEqual(written["reason"], "focus lost before capture")
            self.assertFalse(written["full_desktop"])

    def test_degenerate_client_bounds_are_rejected(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as name:
            platform = FakePlatform()
            platform.client_bounds = (10, 10, 0, 0)
            guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
            policy = CapturePolicy(platform, guard, platform.hwnd, platform.root_pid,
                                   Path(name), "d" * 64, EvidenceLog())
            with self.assertRaises(CaptureError):
                policy.capture("empty.png")
            self.assertEqual(platform.grabbed, [])

    def test_focus_loss_during_capture_discards_pixels(self):
        with tempfile.TemporaryDirectory() as directory:
            platform, _, evidence, policy = self.make(directory)

            def lose_focus(event):
                if event[0] == "grab":
                    platform.foreground = 12345

            platform.hook = lose_focus
            with self.assertRaises(FocusLost):
                policy.capture("lost.png")
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertEqual(evidence.records, [])

    def test_focus_is_rechecked_after_bounds_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            platform, _, _, policy = self.make(directory)

            def lose_focus(event):
                if event[0] == "client_bounds":
                    platform.foreground = 12345

            platform.hook = lose_focus
            with self.assertRaises(FocusLost):
                policy.capture("lost.png")
            self.assertEqual(platform.grabbed, [])


if __name__ == "__main__":
    unittest.main()

