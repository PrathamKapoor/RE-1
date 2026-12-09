"""Drive a native packaged scene through Windows user32 input, with screenshot evidence."""

import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import time

from PIL import ImageGrab

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--launcher", required=True, type=Path)
parser.add_argument("--evidence", required=True, type=Path)
parser.add_argument("--title", default="Relay Annex")
args = parser.parse_args()
args.launcher = args.launcher.resolve()
args.evidence.mkdir(parents=True, exist_ok=True)

user32 = ctypes.WinDLL("user32", use_last_error=True)
# Use physical pixels for both Win32 client bounds and Pillow's desktop crop.
user32.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
if not user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
    raise ctypes.WinError(ctypes.get_last_error())

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.SetActiveWindow.argtypes = [wintypes.HWND]
user32.SetActiveWindow.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
    ]


kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32)]
kernel32.Process32NextW.restype = wintypes.BOOL

process = subprocess.Popen(["cmd.exe", "/c", str(args.launcher)], cwd=str(args.launcher.parent))
report = {"launcher": str(args.launcher), "pid": process.pid, "input_method": "Windows user32 physical scancodes and mouse events", "actions": []}


def descendant_pids():
    snapshot = kernel32.CreateToolhelp32Snapshot(2, 0)
    if snapshot == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    parents = {}
    try:
        entry = PROCESSENTRY32()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            parents[entry.th32ProcessID] = entry.th32ParentProcessID
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    descendants = {process.pid}
    changed = True
    while changed:
        changed = False
        for child, parent in parents.items():
            if parent in descendants and child not in descendants:
                descendants.add(child)
                changed = True
    return descendants


def find_window():
    found = []
    pids = descendant_pids()

    @ENUMPROC
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, len(title))
        if owner.value in pids and user32.IsWindowVisible(hwnd) and title.value.startswith(args.title):
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def capture(name):
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise ctypes.WinError(ctypes.get_last_error())
    top_left = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(top_left)):
        raise ctypes.WinError(ctypes.get_last_error())
    path = args.evidence / name
    bounds = (top_left.x, top_left.y, top_left.x + rect.right, top_left.y + rect.bottom)
    ImageGrab.grab(bbox=bounds, all_screens=True).save(path)
    report.setdefault("screenshots", []).append(str(path))
    report.setdefault("client_bounds_px", {})[name] = bounds


def key(code, pressed):
    scan = user32.MapVirtualKeyW(code, 0)
    user32.keybd_event(code, scan, 8 if pressed else 10, 0)


def tap(code):
    key(code, True)
    time.sleep(0.1)
    key(code, False)
    report["actions"].append(f"key {code:#x} tap")


try:
    deadline = time.monotonic() + 20
    hwnd = None
    while hwnd is None and time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Launcher exited before window creation: {process.returncode}")
        hwnd = find_window()
        time.sleep(0.1)
    if hwnd is None:
        raise RuntimeError("No matching native game window appeared")
    report["window"] = int(hwnd)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 3)
    user32.mouse_event(0x0008, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(0x0010, 0, 0, 0, 0)
    user32.SetForegroundWindow(hwnd)
    focused = False
    for _ in range(50):
        if user32.GetForegroundWindow() == hwnd:
            focused = True
            break
        time.sleep(0.1)
    if not focused:
        capture("focus-failure.png")
        raise RuntimeError("Could not focus native game window")
    time.sleep(2)
    capture("01-entry.png")

    key(0x57, True)
    time.sleep(2.0)
    key(0x57, False)
    report["actions"].append("W hold 2.0s")
    tap(0x45)
    time.sleep(0.7)
    key(0x57, True)
    time.sleep(1.2)
    key(0x57, False)
    report["actions"].append("E then W hold 1.2s")
    capture("02-moved.png")

    user32.mouse_event(0x0008, 0, 0, 0, 0)
    time.sleep(0.5)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    user32.mouse_event(0x0010, 0, 0, 0, 0)
    report["actions"].append("RMB aim and LMB fire")
    user32.mouse_event(0x0001, 120, 20, 0, 0)
    report["actions"].append("Relative mouse move 120,20")
    time.sleep(0.4)
    capture("03-fire.png")

    tap(0x74)  # F5
    time.sleep(0.4)
    tap(0x78)  # F9
    time.sleep(0.4)
    capture("04-load.png")
    tap(0x52)  # R
    time.sleep(0.5)
    capture("05-reset.png")
    tap(0x1B)  # Escape
    time.sleep(0.4)
    capture("06-pause.png")
    report["process_running_after_input"] = process.poll() is None
finally:
    if process.poll() is None and "hwnd" in locals() and hwnd:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        report["cleanup_error"] = "Owned launcher did not exit after WM_CLOSE"
    report["exit_code"] = process.returncode
    (args.evidence / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

print(json.dumps(report, indent=2))
