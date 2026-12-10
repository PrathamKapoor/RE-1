"""Record an actual visible reconstructed-gameplay session with physical inputs."""

import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / "build/RelayAnnex"
AUDIT = ROOT / "reports/progress-audit-20h"
SCREENSHOTS = AUDIT / "screenshots"
VIDEO = AUDIT / "recordings/gameplay_demonstration.avi"
CONSOLE = AUDIT / "logs/gameplay_console.log"
RESULT = AUDIT / "logs/gameplay_demo_result.json"
ENGINE = BUILD / "Godot_v4.6.3-stable_windows_arm64_console.exe"
PACK = BUILD / "Reconstruction.pck"

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
if not user32.SetProcessDpiAwarenessContext(-4):
    raise ctypes.WinError(ctypes.get_last_error())
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

env = os.environ.copy()
env["APPDATA"] = str(AUDIT / "logs/user-data")
env["LOCALAPPDATA"] = env["APPDATA"]
console_handle = CONSOLE.open("w", encoding="utf-8")
process = subprocess.Popen([
    str(ENGINE), "--main-pack", str(PACK), "--write-movie", str(VIDEO),
    "--max-fps", "60", "--print-fps", "-t", "--", "--reconstruction",
    str(BUILD / "Reconstruction"),
], cwd=BUILD, env=env, stdout=console_handle, stderr=subprocess.STDOUT,
    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)

started_wall = datetime.now(timezone.utc)
started = time.monotonic()
report = {
    "task": "observable_reconstructed_gameplay_demo",
    "build": {
        "launcher": str(ENGINE), "pack": str(PACK),
        "pack_sha256": hashlib.sha256(PACK.read_bytes()).hexdigest(),
        "mode": "visible_foreground_real_time_with_godot_write_movie",
    },
    "save_isolation": env["APPDATA"],
    "process_id": process.pid,
    "started_at": started_wall.isoformat().replace("+00:00", "Z"),
    "actions": [], "screenshots": [],
}
hwnd = None


def elapsed():
    return round(time.monotonic() - started, 3)


def action(label):
    entry = {"elapsed_seconds": elapsed(), "action": label}
    report["actions"].append(entry)
    print(json.dumps(entry), flush=True)


def find_window():
    found = []
    @ENUMPROC
    def visit(candidate, _):
        if user32.IsWindowVisible(candidate):
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(candidate, title, 512)
            if title.value.startswith("Relay Annex"):
                found.append(candidate)
                return False
        return True
    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def capture(name, feature):
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    top_left = wintypes.POINT()
    user32.ClientToScreen(hwnd, ctypes.byref(top_left))
    bounds = (top_left.x, top_left.y, top_left.x + rect.right, top_left.y + rect.bottom)
    path = SCREENSHOTS / name
    ImageGrab.grab(bbox=bounds, all_screens=True).save(path)
    report["screenshots"].append({
        "file": f"screenshots/{name}", "feature": feature,
        "elapsed_seconds": elapsed(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "build_sha256": report["build"]["pack_sha256"], "client_bounds_px": bounds,
    })
    action(f"capture {name}: {feature}")


def key(code, pressed):
    scan = user32.MapVirtualKeyW(code, 0)
    user32.keybd_event(code, scan, 8 if pressed else 10, 0)


def tap(code):
    key(code, True)
    time.sleep(0.12)
    key(code, False)
    time.sleep(0.18)


def hold(codes, seconds, label):
    for code in codes:
        key(code, True)
    action(f"{label} for {seconds:.2f}s")
    time.sleep(seconds)
    for code in reversed(codes):
        key(code, False)
    time.sleep(0.3)


def mouse_move(dx, dy):
    user32.mouse_event(1, dx & 0xFFFFFFFF, dy & 0xFFFFFFFF, 0, 0)
    action(f"relative mouse move {dx},{dy}")
    time.sleep(0.7)


try:
    deadline = time.monotonic() + 20
    while hwnd is None and time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Game exited before window creation: {process.returncode}")
        hwnd = find_window()
        time.sleep(0.1)
    if hwnd is None:
        raise RuntimeError("No visible Relay Annex window appeared")
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 3)
    user32.mouse_event(8, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(16, 0, 0, 0, 0)
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        raise RuntimeError("Could not establish actual foreground focus")
    report["window"] = int(hwnd)
    time.sleep(1.5)

    tap(0x52)
    action("R reset to a deterministic west-room start")
    capture("01-west-start.png", "Fresh west-room start after physical R reset")
    hold([0x57], 1.5, "W forward")
    hold([0x53], 1.0, "S backward")
    hold([0x41], 1.0, "A left")
    hold([0x44], 1.0, "D right")
    capture("02-directional-movement.png", "Camera-relative movement in four directions")
    hold([0x10, 0x57], 2.0, "Shift+W run")
    capture("03-running.png", "Running and character movement animation")
    mouse_move(360, 0)
    mouse_move(-360, 0)
    mouse_move(0, 90)
    capture("04-camera-turn.png", "Continuous mouse camera yaw and pitch")
    user32.mouse_event(8, 0, 0, 0, 0)
    action("RMB aim transition")
    time.sleep(1.0)
    capture("05-shoulder-aim.png", "Over-the-shoulder aim and FOV transition")
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.12)
    user32.mouse_event(4, 0, 0, 0, 0)
    action("LMB fire")
    time.sleep(0.7)
    capture("06-weapon-fire.png", "Weapon firing and ammunition consumption")
    user32.mouse_event(16, 0, 0, 0, 0)
    action("RMB release")
    tap(0x1B)
    capture("07-pause.png", "Pause interface")
    tap(0x1B)
    action("Esc resume")

    tap(0x52)
    action("R reset before progression demonstration")
    hold([0x57], 2.0, "W approach ceramic fuse")
    tap(0x45)
    action("E collect ceramic fuse")
    capture("08-fuse-inventory.png", "Environmental pickup and inventory update")
    hold([0x57], 1.2, "W approach relay")
    tap(0x45)
    action("E install ceramic fuse")
    time.sleep(0.5)
    capture("09-powered-relay.png", "Puzzle interaction and powered relay")
    tap(0x45)
    action("E open partition door")
    hold([0x57], 2.0, "W through partition doorway")
    capture("10-east-transition.png", "Doorway traversal and east-room transition")
    tap(0x74)
    action("F5 save checkpoint")
    capture("11-checkpoint-save.png", "Versioned checkpoint saving")
    hold([0x53], 1.0, "S move away from checkpoint")
    tap(0x78)
    action("F9 restore checkpoint")
    capture("12-checkpoint-load.png", "Checkpoint loading and state restoration")
    tap(0x31)
    action("1 use medkit interface")
    tap(0x32)
    action("2 use charge-pack interface")
    capture("13-inventory-interface.png", "Inventory and resource-management interface")
    tap(0x52)
    action("R reset after demonstration")
    capture("14-reset.png", "Gameplay reset without direct state manipulation")
    tap(0x1B)
    capture("15-demo-complete-paused.png", "Demonstration complete with inputs released")
finally:
    for code in (0x57, 0x53, 0x41, 0x44, 0x10, 0x45, 0x52, 0x1B):
        key(code, False)
    user32.mouse_event(4, 0, 0, 0, 0)
    user32.mouse_event(16, 0, 0, 0, 0)
    report["ended_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report["duration_seconds"] = elapsed()
    if hwnd:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        report["cleanup_error"] = "Owned game did not exit within 10 seconds"
    console_handle.close()
    report["process_exit_code"] = process.returncode
    report["video"] = {
        "file": "recordings/gameplay_demonstration.avi",
        "exists": VIDEO.exists(),
        "bytes": VIDEO.stat().st_size if VIDEO.exists() else 0,
        "format": "Godot write-movie AVI",
    }
    RESULT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"duration_seconds": report["duration_seconds"],
                      "exit_code": process.returncode, "video": report["video"]}), flush=True)
