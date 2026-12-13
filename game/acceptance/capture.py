"""Game-only external screenshots, never an unrelated desktop crop."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable, Optional

from .errors import AcceptanceError, CaptureError, FocusLost, OwnershipError
from .report import EvidenceLog


class CapturePolicy:
    """External capture restricted to the owned window's client rectangle.

    An engine-provided game-only capture callback is preferred. Otherwise the
    OS grab targets the verified window's client surface. When focus is lost,
    no screenshot is taken at all: a JSON marker is preserved instead, so
    failure evidence cannot contain unrelated desktop content.
    """

    def __init__(self, platform, guard, hwnd: int, owner_pid: int,
                 evidence_dir: Path, build_sha256: str, log: EvidenceLog, *,
                 engine_capture: Optional[Callable[[str, tuple], bytes]] = None,
                 settle_seconds: float = 0.0, sleeper: Callable[[float], None] = time.sleep):
        self.platform = platform
        self.guard = guard
        self.hwnd = hwnd
        self.owner_pid = owner_pid
        self.evidence_dir = Path(evidence_dir)
        self.build_sha256 = build_sha256
        self.log = log
        self.engine_capture = engine_capture
        self.settle_seconds = settle_seconds
        self.sleeper = sleeper
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

    def _bounds(self) -> tuple[int, int, int, int]:
        left, top, width, height = self.platform.get_client_bounds(self.hwnd)
        if width <= 0 or height <= 0 or width > 8192 or height > 8192:
            raise CaptureError(f"invalid game client bounds: {(left, top, width, height)}")
        return int(left), int(top), int(width), int(height)

    def capture(self, name: str, *, failure_reason: str | None = None) -> dict:
        if Path(name).name != name or Path(name).suffix.lower() != ".png":
            raise CaptureError(f"invalid screenshot filename: {name!r}")
        if self.settle_seconds > 0.0:
            self.sleeper(self.settle_seconds)
        self.guard.require(f"screenshot {name}")
        bounds = self._bounds()
        method = "game_window_client"
        data = b""
        if self.engine_capture is not None:
            self.guard.require(f"engine screenshot {name}")
            data = self.engine_capture(name, bounds) or b""
            if data:
                method = "engine"
        if not data:
            self.guard.require(f"client screenshot {name}")
            try:
                data = self.platform.grab(self.hwnd, bounds)
            except OSError as exc:
                raise CaptureError(f"game-only capture failed for {name}: {exc}") from exc
        if not data:
            raise CaptureError(f"game-only capture produced no bytes for {name}")
        self.guard.require(f"completed screenshot {name}")
        path = self.evidence_dir / name
        path.write_bytes(data)
        record = {
            "file": name,
            "path": str(path),
            "bounds_px": list(bounds),
            "capture_method": method,
            "full_desktop": False,
            "focus_verified": True,
            "hwnd": self.hwnd,
            "owner_pid": self.owner_pid,
            "build_sha256": self.build_sha256,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        if failure_reason:
            record["failure_reason"] = failure_reason
        return self.log.add(record)

    def capture_failure(self, name: str, reason: str) -> dict:
        """Preserve failure evidence without capturing unrelated desktop pixels."""
        try:
            return self.capture(name, failure_reason=reason)
        except (FocusLost, OwnershipError, AcceptanceError):
            marker = self.evidence_dir / (Path(name).stem + ".json")
            payload = {
                "file": marker.name,
                "reason": reason,
                "skipped": True,
                "full_desktop": False,
                "focus_verified": False,
                "hwnd": self.hwnd,
                "owner_pid": self.owner_pid,
                "build_sha256": self.build_sha256,
            }
            marker.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            payload["path"] = str(marker)
            return self.log.add(payload)
