"""Window selection requires an owning process descended from the launcher."""

from __future__ import annotations

from .errors import OwnershipError
from .platform import WindowInfo


def find_owned_window(platform, root_pid: int, title_prefix: str) -> WindowInfo:
    """Return the unique, visible window whose owner is in the launched process tree."""
    descendants = set(platform.descendant_pids(root_pid))
    descendants.add(root_pid)
    candidates = [
        window for window in platform.enum_windows()
        if window.visible
        and window.title.startswith(title_prefix)
        and window.pid in descendants
    ]
    if not candidates:
        raise OwnershipError(
            f"no visible window titled {title_prefix!r} is owned by process tree "
            f"rooted at pid {root_pid}")
    if len(candidates) > 1:
        raise OwnershipError(
            "ambiguous owned windows: " + ", ".join(f"{w.hwnd}/{w.pid}" for w in candidates))
    return candidates[0]
