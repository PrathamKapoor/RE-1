"""Reusable physical-OS-input acceptance harness for packaged gameplay.

Every module here is deliberately platform-injectable: the real Windows
implementation lives in :mod:`game.acceptance.win32`, while tests use scripted
fakes. Nothing in this package writes game state, modifies progression flags,
teleports a player, grants items or unlocks doors. The only telemetry is a
read-only reader for checkpoints the game itself wrote after physical input.
"""

from __future__ import annotations

__all__ = [
    "capture", "errors", "focus", "input", "milestones", "platform",
    "provenance", "report", "runner", "sandbox", "telemetry", "win32",
]
