"""Physical OS input with focus gating and unconditional release on failure."""

from __future__ import annotations

import time
from typing import Callable, Iterable

from .errors import InputError
from .report import AttemptLog

TAP_SECONDS = 0.15


class InputSession:
    """Send physical inputs only through a verified foreground game window."""

    def __init__(self, platform, guard, log: AttemptLog, *,
                 sleeper: Callable[[float], None] = time.sleep,
                 tap_seconds: float = TAP_SECONDS):
        self.platform = platform
        self.guard = guard
        self.log = log
        self.sleeper = sleeper
        self.tap_seconds = tap_seconds
        self.held_keys: set[int] = set()
        self.held_mouse: set[str] = set()
        self.releases: list[dict] = []
        guard.on_recovery = self.release_all

    def _key(self, code: int, pressed: bool, context: str) -> None:
        self.guard.require(context)
        if pressed:
            self.held_keys.add(code)
        self.platform.send_key(code, pressed)
        if not pressed:
            self.held_keys.discard(code)

    def tap(self, code: int, label: str) -> dict:
        try:
            self._key(code, True, f"{label} press")
            self.sleeper(self.tap_seconds)
            self._key(code, False, f"{label} release")
        except BaseException:
            self.release_all(f"failure during {label}")
            raise
        return self.log.add("tap", label, key=code)

    def hold(self, codes: Iterable[int], seconds: float, label: str) -> tuple[dict, dict]:
        codes = list(codes)
        press = None
        try:
            for code in codes:
                self._key(code, True, f"{label} press")
            press = self.log.add("hold_press", label, keys=codes, seconds=seconds)
            slices = max(1, int(seconds / 0.1) + 1)
            for _ in range(slices):
                self.sleeper(seconds / slices)
                for code in codes:
                    self.guard.require(f"{label} hold")
            for code in reversed(codes):
                self._key(code, False, f"{label} release")
        except BaseException:
            self.release_all(f"failure during {label}")
            raise
        release = self.log.add("hold_release", label, keys=codes, seconds=seconds)
        return press, release

    def mouse_button(self, button: str, pressed: bool, label: str) -> dict:
        try:
            self.guard.require(f"{label} {'press' if pressed else 'release'}")
            if pressed:
                self.held_mouse.add(button)
            self.platform.send_mouse_button(button, pressed)
            self.sleeper(self.tap_seconds)
            if not pressed:
                self.held_mouse.discard(button)
        except BaseException:
            self.release_all(f"failure during {label}")
            raise
        return self.log.add("mouse_button", label, button=button, pressed=pressed)

    def mouse_move(self, dx: int, dy: int, label: str) -> dict:
        try:
            self.guard.require(label)
            self.platform.send_mouse_move(dx, dy)
        except BaseException:
            self.release_all(f"failure during {label}")
            raise
        return self.log.add("mouse_move", label, dx=dx, dy=dy)

    def release_all(self, reason: str) -> None:
        """Release every held input, even when focus is lost; safe to repeat."""
        errors = []
        for kind, held, send in (("key", self.held_keys, self.platform.send_key),
                                 ("mouse", self.held_mouse, self.platform.send_mouse_button)):
            for value in sorted(held):
                try:
                    send(value, False)
                except Exception as exc:
                    errors.append(f"{kind}:{value}: {exc}")
                else:
                    held.remove(value)
                    self.releases.append({"input": f"{kind}:{value}", "reason": reason})
        if errors:
            raise InputError("could not release held inputs: " + "; ".join(errors))
