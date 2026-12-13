"""Platform protocol shared by the real Windows driver and test doubles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    visible: bool
    pid: int


class Platform:
    """Duck-typed interface; the harness never imports ctypes directly."""

    def set_dpi_awareness(self) -> None:
        raise NotImplementedError

    def create_process(self, argv: Sequence[str], cwd: str, env: dict, log_path: str) -> Any:
        raise NotImplementedError

    def descendant_pids(self, root_pid: int) -> set[int]:
        raise NotImplementedError

    def enum_windows(self) -> Iterable[WindowInfo]:
        raise NotImplementedError

    def is_window_visible(self, hwnd: int) -> bool:
        raise NotImplementedError

    def foreground_hwnd(self) -> Optional[int]:
        raise NotImplementedError

    def set_foreground(self, hwnd: int) -> bool:
        raise NotImplementedError

    def show_window(self, hwnd: int) -> None:
        raise NotImplementedError

    def bring_to_front(self, hwnd: int) -> None:
        raise NotImplementedError

    def get_client_bounds(self, hwnd: int) -> tuple[int, int, int, int]:
        """Return (left, top, width, height) in physical screen pixels."""
        raise NotImplementedError

    def grab(self, hwnd: int, bounds: tuple[int, int, int, int]) -> bytes:
        """Capture the specified window's client surface without reading the desktop."""
        raise NotImplementedError

    def send_key(self, code: int, pressed: bool) -> None:
        raise NotImplementedError

    def send_mouse_button(self, button: str, pressed: bool) -> None:
        raise NotImplementedError

    def send_mouse_move(self, dx: int, dy: int) -> None:
        raise NotImplementedError

    def post_wm_close(self, hwnd: int) -> None:
        raise NotImplementedError

    def terminate_process(self, process: Any) -> None:
        raise NotImplementedError
