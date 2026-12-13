"""Deterministic, Windows-free doubles for the acceptance harness.

The fakes deliberately record every platform interaction so tests can prove
that focus was checked before each physical input and external screenshot.
They never touch the real desktop or a real game process.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from game.acceptance.platform import WindowInfo

# A valid 1x1 PNG; enough for capture tests that only inspect bytes and paths.
PNG_1X1 = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
           b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
           b"\x00\x00\x00\nIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x05"
           b"\x02\x00\xa2\x9c\xf8\xd2\x00\x00\x00\x00IEND\xaeB`\x82")


@dataclass
class FakeProcess:
    pid: int
    returncode: Optional[int] = None
    waited: list = field(default_factory=list)
    terminated: bool = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.waited.append(timeout)
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -9


class FakePlatform:
    """Scriptable platform implementing the harness platform protocol."""

    def __init__(self, root_pid: int = 4242, hwnd: int = 7788, title: str = "Relay Annex"):
        self.root_pid = root_pid
        self.hwnd = hwnd
        self.title = title
        self.windows: list[WindowInfo] = [
            WindowInfo(hwnd=hwnd, title=title, visible=True, pid=root_pid)
        ]
        self.descendants: set[int] = {root_pid, root_pid + 1}
        self.foreground: Optional[int] = hwnd
        self.client_bounds = (320, 210, 1600, 930)
        self.events: list[tuple] = []
        self.hook: Optional[Callable[[tuple], None]] = None
        self.refuse_foreground = False
        self.raise_on_grab = False
        self.process = FakeProcess(pid=root_pid)
        self.last_launch: Optional[dict] = None
        self.grabbed: list[tuple] = []
        self.closed_windows: list[int] = []
        self.engine_captures: list[tuple] = []

    def _event(self, event: tuple):
        self.events.append(event)
        if self.hook is not None:
            self.hook(event)

    # --- process / window discovery ------------------------------------ #
    def set_dpi_awareness(self):
        self._event(("dpi",))

    def create_process(self, argv, cwd, env, log_path):
        self._event(("launch", tuple(argv), str(cwd), dict(env), str(log_path)))
        self.last_launch = {"argv": list(argv), "cwd": cwd, "env": dict(env), "log": log_path}
        return self.process

    def descendant_pids(self, root_pid):
        self._event(("descendants", root_pid))
        return set(self.descendants)

    def enum_windows(self):
        self._event(("enum_windows",))
        return list(self.windows)

    def is_window_visible(self, hwnd):
        self._event(("visible", hwnd))
        return any(w.hwnd == hwnd and w.visible for w in self.windows)

    # --- focus ---------------------------------------------------------- #
    def foreground_hwnd(self):
        self._event(("foreground", self.foreground))
        return self.foreground

    def set_foreground(self, hwnd):
        self._event(("set_foreground", hwnd))
        if self.refuse_foreground:
            return False
        self.foreground = hwnd
        return True

    def show_window(self, hwnd):
        self._event(("show", hwnd))

    def bring_to_front(self, hwnd):
        self._event(("front", hwnd))

    def get_client_bounds(self, hwnd):
        self._event(("client_bounds", hwnd))
        return self.client_bounds

    def grab(self, hwnd, bounds):
        self._event(("grab", tuple(bounds)))
        self.grabbed.append((hwnd, tuple(bounds)))
        if self.raise_on_grab:
            raise OSError("synthetic capture failure")
        return PNG_1X1

    def engine_grab(self, name, bounds):
        self.engine_captures.append((name, tuple(bounds)))
        return PNG_1X1

    # --- physical input -------------------------------------------------- #
    def send_key(self, code, pressed):
        self._event(("key", code, pressed, self.foreground))
        if self.key_effect is not None:
            self.key_effect(code, pressed)

    key_effect: Optional[Callable[[int, bool], None]] = None

    def send_mouse_button(self, button, pressed):
        self._event(("mouse_button", button, pressed, self.foreground))

    def send_mouse_move(self, dx, dy):
        self._event(("mouse_move", dx, dy, self.foreground))

    # --- cleanup --------------------------------------------------------- #
    def post_wm_close(self, hwnd):
        self._event(("wm_close", hwnd))
        self.closed_windows.append(hwnd)
        self.process.returncode = 0

    def terminate_process(self, process):
        self._event(("terminate", process.pid))
        process.terminate()

    # --- helpers --------------------------------------------------------- #
    def events_of(self, kind: str):
        return [e for e in self.events if e[0] == kind]

    def add_unrelated_window(self, hwnd: int, pid: int, title: str = "Relay Annex - notes"):
        self.windows.insert(0, WindowInfo(hwnd=hwnd, title=title, visible=True, pid=pid))


def sandbox_paths(sandbox) -> Path:
    """Return the directory where the simulated game writes checkpoints."""
    return Path(sandbox.env["APPDATA"]) / "Godot" / "app_userdata" / sandbox.app_name / sandbox.save_layout


def write_checkpoint(sandbox, data: dict) -> Path:
    """Test-only stand-in for the game's own F5 checkpoint write."""
    directory = sandbox_paths(sandbox)
    directory.mkdir(parents=True, exist_ok=True)
    generation = 1 + len(list(directory.glob("*.json")))
    path = directory / f"{generation:020d}-{'a' * 32}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def write_launched_checkpoint(platform, data: dict) -> Path:
    """Simulate the game writing a checkpoint into its redirected APPDATA."""
    if platform.last_launch is None:
        raise RuntimeError("simulated game has not been launched")
    appdata = Path(platform.last_launch["env"]["APPDATA"])
    directory = appdata / "Godot" / "app_userdata" / "Relay Annex" / "reconstruction-progression"
    directory.mkdir(parents=True, exist_ok=True)
    generation = 1 + len(list(directory.glob("*.json")))
    path = directory / f"{generation:020d}-{'a' * 32}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def base_state(**overrides) -> dict:
    state = {
        "version": 1,
        "room": "west",
        "position": [0.0, 1.6, -3.0],
        "yaw": 0.0,
        "pitch": 0.0,
        "health": 100,
        "ammo": 8,
        "inventory": {},
        "acquired": {},
        "doors": {"partition": False},
        "powered": False,
        "completed": False,
        "layout": "reconstruction-west-east-v1",
    }
    state.update(overrides)
    return state


CHECKPOINT_NAME = re.compile(r"^\d{20}-[0-9a-f]{32}\.json$")
