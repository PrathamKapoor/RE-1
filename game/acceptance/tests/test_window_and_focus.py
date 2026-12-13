"""Window ownership and focus guards must fail closed."""

from __future__ import annotations

import unittest

from game.acceptance.errors import FocusLost, OwnershipError
from game.acceptance.focus import FocusGuard
from game.acceptance.window import find_owned_window

from game.acceptance.tests.fakes import FakePlatform


class WindowOwnershipTests(unittest.TestCase):
    def test_ignores_same_titled_window_owned_by_another_process(self):
        platform = FakePlatform()
        platform.add_unrelated_window(hwnd=9999, pid=5555, title="Relay Annex - impostor")
        window = find_owned_window(platform, platform.root_pid, "Relay Annex")
        self.assertEqual(window.hwnd, platform.hwnd)
        self.assertEqual(window.pid, platform.root_pid)

    def test_fails_when_only_an_unowned_window_matches(self):
        platform = FakePlatform()
        platform.windows = []
        platform.add_unrelated_window(hwnd=9999, pid=5555, title="Relay Annex notes")
        with self.assertRaises(OwnershipError):
            find_owned_window(platform, platform.root_pid, "Relay Annex")

    def test_ambiguous_owned_windows_are_rejected(self):
        platform = FakePlatform()
        platform.windows.append(type(platform.windows[0])(
            hwnd=8888, title="Relay Annex second", visible=True, pid=platform.root_pid + 1))
        with self.assertRaises(OwnershipError):
            find_owned_window(platform, platform.root_pid, "Relay Annex")

    def test_descendant_pid_set_is_used_for_ownership(self):
        platform = FakePlatform()
        platform.descendants = {platform.root_pid + 1}
        platform.windows = [type(platform.windows[0])(
            hwnd=6666, title="Relay Annex child", visible=True, pid=platform.root_pid + 1)]
        window = find_owned_window(platform, platform.root_pid, "Relay Annex")
        self.assertEqual(window.pid, platform.root_pid + 1)


class FocusGuardTests(unittest.TestCase):
    def test_each_require_checks_foreground_before_use(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        guard.require("first")
        guard.require("second")
        foreground_checks = [e for e in platform.events if e[0] == "foreground"]
        self.assertEqual(len(foreground_checks), 2)
        self.assertTrue(all(e[1] == platform.hwnd for e in foreground_checks))

    def test_focus_loss_releases_nothing_but_raises_and_refocuses(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        guard.require("start")
        platform.foreground = 12345  # another application took focus
        with self.assertRaises(FocusLost) as ctx:
            guard.require("key press")
        self.assertIn("key press", str(ctx.exception))
        self.assertIn("set_foreground", [e[0] for e in platform.events])

    def test_bounded_recovery_succeeds_when_focus_can_be_restored(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        guard.require("start")
        platform.foreground = 12345
        recovered = guard.recover("mid-run focus loss")
        self.assertTrue(recovered)
        guard.require("after recovery")
        self.assertEqual(platform.foreground, platform.hwnd)

    def test_unrecoverable_focus_loss_is_fatal(self):
        platform = FakePlatform()
        platform.refuse_foreground = True
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid})
        platform.foreground = 12345
        self.assertFalse(guard.recover("mid-run focus loss"))
        with self.assertRaises(FocusLost):
            guard.require("input after failed recovery")

    def test_focus_guard_rejects_window_that_is_no_longer_owned(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid + 99})
        with self.assertRaises(OwnershipError):
            guard.require("stale window")

    def test_recovery_does_not_raise_an_unowned_window(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid + 99})
        platform.foreground = 12345
        self.assertFalse(guard.recover("stale window"))
        self.assertEqual(platform.events_of("show"), [])
        self.assertEqual(platform.events_of("set_foreground"), [])

    def test_focus_loss_during_ownership_lookup_fails_the_gate(self):
        platform = FakePlatform()
        guard = FocusGuard(platform, platform.hwnd, {platform.root_pid}, sleeper=lambda _: None)

        def lose_focus(event):
            if event[0] == "enum_windows":
                platform.foreground = 12345

        platform.hook = lose_focus
        with self.assertRaises(FocusLost):
            guard.require("key press")


if __name__ == "__main__":
    unittest.main()

