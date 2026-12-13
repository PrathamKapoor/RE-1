"""Read-only checkpoint telemetry written by the game after physical F5 input."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import re

from .errors import TelemetryError
from .sandbox import CHECKPOINT_LAYOUT

CHECKPOINT_NAME = re.compile(r"^\d{20}-[0-9a-f]{32}\.json$")


@dataclass(frozen=True)
class Checkpoint:
    path: Path
    sha256: str
    data: dict


@dataclass
class CheckpointTelemetry:
    """Only reads the newest checkpoint from the run's isolated save directory."""

    sandbox: object
    reads: list[dict] = field(default_factory=list)
    expected_layout: str | None = None
    rooms: frozenset[str] = frozenset({"west", "east"})
    required_door: str = "partition"

    def directory(self) -> Path:
        return (Path(self.sandbox.env["APPDATA"]) / "Godot" / "app_userdata"
                / self.sandbox.app_name / self.sandbox.save_layout)

    def read_latest(self) -> Checkpoint | None:
        save_root = Path(self.sandbox.save_root).resolve()
        directory = self.directory().resolve()
        if not directory.is_relative_to(save_root):
            raise TelemetryError("checkpoint directory is outside the isolated save root")
        if not directory.is_dir():
            return None
        names = [p.name for p in directory.iterdir()
                 if p.is_file() and CHECKPOINT_NAME.fullmatch(p.name)]
        if not names:
            return None
        path = directory / max(names)
        try:
            if path.resolve(strict=True).parent != directory:
                raise TelemetryError("checkpoint path is outside the isolated save directory")
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TelemetryError(f"checkpoint {path} is unreadable: {exc}") from exc
        if (not isinstance(data, dict) or type(data.get("version")) not in (int, float)
                or data["version"] != 1 or data.get("room") not in self.rooms):
            raise TelemetryError(f"checkpoint {path} has no valid version/room")
        layout = self.expected_layout or CHECKPOINT_LAYOUT
        if data.get("layout") != layout:
            raise TelemetryError(f"checkpoint {path} layout does not match {layout}")
        for key in ("inventory", "acquired", "doors"):
            if not isinstance(data.get(key), dict):
                raise TelemetryError(f"checkpoint {path} has no valid {key}")
        position = data.get("position")
        if (not isinstance(position, list) or len(position) != 3
                or any(type(value) not in (int, float) or not math.isfinite(value)
                       for value in position)):
            raise TelemetryError(f"checkpoint {path} has no valid position")
        if (any(type(data.get(key)) is not bool for key in ("powered", "completed"))
                or any(value is not True for value in data["acquired"].values())
                or (self.required_door and type(data["doors"].get(self.required_door)) is not bool)):
            raise TelemetryError(f"checkpoint {path} has invalid progression flags")
        snapshot = Checkpoint(path=path, sha256=hashlib.sha256(raw).hexdigest(), data=data)
        self.reads.append({"path": str(path), "sha256": snapshot.sha256})
        return snapshot


class LiveTelemetry(CheckpointTelemetry):
    """Read generation-stamped live snapshots from an isolated acceptance directory."""

    def __init__(self, sandbox: object, live_directory: Path, **kwargs):
        super().__init__(sandbox, **kwargs)
        self.live_directory = Path(live_directory).resolve()

    def directory(self) -> Path:
        return self.live_directory


def as_evidence(snapshot: Checkpoint | None, sandbox: object) -> dict:
    if snapshot is None:
        return {"path": "", "sha256": "", "save_root": str(sandbox.save_root),
                "available": False}
    return {
        "path": str(snapshot.path),
        "sha256": snapshot.sha256,
        "save_root": str(sandbox.save_root),
        "available": True,
        "state": {
            "room": snapshot.data.get("room"),
            "position": snapshot.data.get("position"),
            "inventory": snapshot.data.get("inventory"),
            "acquired": snapshot.data.get("acquired"),
            "doors": snapshot.data.get("doors"),
            "powered": snapshot.data.get("powered"),
            "completed": snapshot.data.get("completed"),
        },
    }
