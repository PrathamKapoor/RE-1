"""Fail-closed exception types for the acceptance harness."""

from __future__ import annotations


class AcceptanceError(Exception):
    """Base class: acceptance must stop and preserve evidence."""


class IntegrityError(AcceptanceError):
    """Package hash, executable hash or source commit could not be pinned."""


class SandboxError(AcceptanceError):
    """A fresh, isolated save directory could not be created."""


class OwnershipError(AcceptanceError):
    """A window or process could not be tied to the launched game process."""


class FocusLost(AcceptanceError):
    """The game window was not the verified foreground owner for an input."""


class InputError(AcceptanceError):
    """A physical input could not be delivered safely."""


class CaptureError(AcceptanceError):
    """An external screenshot could not be taken as a game-only capture."""


class TelemetryError(AcceptanceError):
    """Read-only game telemetry was missing, malformed or inconsistent."""


class TransitionError(AcceptanceError):
    """A milestone's expected state transition did not happen."""

    def __init__(self, message: str, outcome: dict | None = None):
        super().__init__(message)
        self.outcome = outcome
