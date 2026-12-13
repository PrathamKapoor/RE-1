"""Per-run, freshly created save isolation for physical acceptance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import uuid

from .errors import SandboxError

APP_NAME = "Relay Annex"
SAVE_LAYOUT = "reconstruction-progression"          # save directory name
CHECKPOINT_LAYOUT = "reconstruction-west-east-v1"  # declared snapshot layout
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass
class RunSandbox:
    task_id: str
    run_id: str
    root: Path
    save_root: Path
    evidence: Path
    env: dict = field(default_factory=dict, repr=False)
    app_name: str = APP_NAME
    save_layout: str = SAVE_LAYOUT

    @property
    def save_dir(self) -> Path:
        """Backward-compatible name for the isolated save root."""
        return self.save_root

    def as_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "root": str(self.root),
            "save_root": str(self.save_root),
            "evidence": str(self.evidence),
            "app_name": self.app_name,
            "save_layout": self.save_layout,
            "fresh": True,
            "environment_redirect": {
                "APPDATA": self.env["APPDATA"],
                "LOCALAPPDATA": self.env["LOCALAPPDATA"],
            },
        }


def create_run_sandbox(base: Path, task_id: str = "B-ACCEPT-001", *,
                       forced_name: str | None = None) -> RunSandbox:
    """Exclusively create a new run directory; an existing path is never reused."""
    base = Path(base).resolve()
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise SandboxError(f"cannot create run base {base}: {exc}") from exc

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    safe_task = _UNSAFE.sub("-", task_id).strip("-") or "run"
    run_id = forced_name or f"{safe_task}-{stamp}-{uuid.uuid4().hex[:8]}"
    if _UNSAFE.search(run_id) or not run_id.strip(".") or run_id.endswith("."):
        raise SandboxError(f"invalid run directory name: {run_id!r}")
    root = base / run_id
    save_root = root / "save-data"
    evidence = root / "evidence"
    try:
        root.mkdir(exist_ok=False)
        save_root.mkdir(exist_ok=False)
        evidence.mkdir(exist_ok=False)
    except OSError as exc:
        raise SandboxError(f"run directory is not fresh: {root}: {exc}") from exc

    env = os.environ.copy()
    env["APPDATA"] = str(save_root)
    env["LOCALAPPDATA"] = str(save_root)
    return RunSandbox(task_id=task_id, run_id=run_id, root=root,
                      save_root=save_root, evidence=evidence, env=env)
