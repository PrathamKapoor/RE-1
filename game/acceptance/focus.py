"""Foreground verification gate used before every input and external capture."""

from __future__ import annotations

import time
from typing import Callable, Optional

from .errors import FocusLost, OwnershipError


class FocusGuard:
    """Verify that the owned game window is the actual foreground window.

    A failed check never permits the caller to send an input or take a
    screenshot. Recovery is best-effort: inputs are released first, the owned
    window is refocused once, and the caller still receives a fatal FocusLost
    so an interrupted attempt can never be reported as an outcome.
    """

    def __init__(self, platform, hwnd: int, owner_pids: set[int], *,
                 recovery_attempts: int = 1, sleeper: Callable[[float], None] = time.sleep):
        self.platform = platform
        self.hwnd = hwnd
        self.owner_pids = set(owner_pids)
        self.recovery_attempts = recovery_attempts
        self.sleeper = sleeper
        self.on_recovery: Optional[Callable[[str], None]] = None
        self.recoveries: list[dict] = []
        self.last_foreground: Optional[int] = None

    def _owned_and_visible(self) -> bool:
        if not self.platform.is_window_visible(self.hwnd):
            return False
        for window in self.platform.enum_windows():
            if window.hwnd == self.hwnd:
                return window.pid in self.owner_pids
        return False

    def check(self) -> bool:
        if not self._owned_and_visible():
            raise OwnershipError(
                f"window {self.hwnd} is no longer owned by the launched process tree")
        self.last_foreground = self.platform.foreground_hwnd()
        return self.last_foreground == self.hwnd

    def require(self, context: str) -> None:
        """Raise unless focus was verified at this exact call site."""
        try:
            if self.check():
                return
        except OwnershipError:
            if self.on_recovery is not None:
                self.on_recovery(context)
            raise
        # Best-effort restore so cleanup and failure captures can target the game,
        # but the caller must still treat this input attempt as failed.
        lost_foreground = self.last_foreground
        self.recover(context)
        raise FocusLost(
            f"focus lost before {context}: expected hwnd {self.hwnd}, "
            f"found {lost_foreground}")

    def recover(self, context: str) -> bool:
        """Release held inputs, then try to restore focus to the owned window."""
        if self.on_recovery is not None:
            self.on_recovery(context)
        for attempt in range(self.recovery_attempts):
            try:
                if not self._owned_and_visible():
                    break
                self.platform.show_window(self.hwnd)
                self.platform.bring_to_front(self.hwnd)
                restored = bool(self.platform.set_foreground(self.hwnd))
                self.sleeper(0.05)
                if restored and self.check():
                    self.recoveries.append(
                        {"context": context, "attempt": attempt, "restored": True})
                    return True
            except (OSError, OwnershipError):
                continue
        self.recoveries.append({"context": context, "attempt": self.recovery_attempts,
                                "restored": False})
        return False
