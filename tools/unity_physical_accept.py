"""Physical-input acceptance for the packaged Unity visual slice, with outcome assertions."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import threading
import time

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[1]


def position(snapshot):
    value = snapshot["playerPosition"]
    return {axis: float(value[axis]) for axis in ("x", "y", "z")}


def angle_delta(before, after):
    return (after - before + 180.0) % 360.0 - 180.0


def percentile(values, quantile):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * quantile) - 1)]


def check(report, name, before, after, predicate, details):
    passed = bool(predicate)
    report["assertions"].append({"name": name, "before": before, "after": after, "details": details, "passed": passed})
    if not passed:
        raise AssertionError(f"{name}: {details}; before={before}; after={after}")


def self_test():
    report = {"assertions": []}
    check(report, "synthetic movement", {"z": 0.0}, {"z": 1.0}, True, "one metre")
    try:
        check(report, "synthetic rejection", {"z": 0.0}, {"z": 1.0}, False, "required movement missing")
    except AssertionError:
        pass
    else:
        raise RuntimeError("Harness accepted a deliberately failed assertion")
    assert abs(angle_delta(350.0, 10.0) - 20.0) < 0.001
    assert position({"playerPosition": {"x": 1, "y": 2, "z": 3}}) == {"x": 1.0, "y": 2.0, "z": 3.0}
    print("harness_self_test_pass")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--title", default="Blackwood House")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    launcher = args.launcher.resolve()
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    telemetry = evidence / "telemetry.json"
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
    user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
    user32.SetProcessDpiAwarenessContext(-4)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ClientToScreen.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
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
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def sha256(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    report = {
        "task_id": "C-PHYSICAL-001",
        "status": "running",
        "launcher": str(launcher),
        "launcher_sha256": sha256(launcher),
        "source_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()),
        "input_method": "Windows user32 physical scancodes and relative mouse events",
        "assertions": [],
        "actions": [],
        "screenshots": [],
        "errors": [],
    }
    engine_dll = launcher.parent / "UnityPlayer.dll"
    if engine_dll.is_file():
        report["unity_player_sha256"] = sha256(engine_dll)
    process = None
    hwnd = None
    held = set()
    process_started = None
    sample_thread = None
    stop_sampling = threading.Event()
    frame_times = []

    def find_window():
        found = []

        @enum_proc
        def visit(window, _):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(window, title, len(title))
            if process is not None and owner.value == process.pid and user32.IsWindowVisible(window) and title.value.startswith(args.title):
                found.append(int(window))
                return False
            return True

        user32.EnumWindows(visit, 0)
        return found[0] if found else None

    def focus():
        if user32.GetForegroundWindow() != hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 3)
            rect = wintypes.RECT()
            if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
                raise ctypes.WinError(ctypes.get_last_error())
            point = wintypes.POINT(rect.right // 2, rect.bottom // 2)
            if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
                raise ctypes.WinError(ctypes.get_last_error())
            user32.SetCursorPos(point.x, point.y)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            time.sleep(0.1)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.25)
        if user32.GetForegroundWindow() != hwnd:
            raise RuntimeError(f"Game window lost foreground focus: foreground={user32.GetForegroundWindow()} expected={hwnd}")

    def capture(name):
        focus()
        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        top_left = wintypes.POINT(0, 0)
        if not user32.ClientToScreen(hwnd, ctypes.byref(top_left)):
            raise ctypes.WinError(ctypes.get_last_error())
        path = evidence / name
        bounds = (top_left.x, top_left.y, top_left.x + rect.right, top_left.y + rect.bottom)
        ImageGrab.grab(bbox=bounds, all_screens=True).save(path)
        report["screenshots"].append({"file": name, "bounds": bounds, "sha256": sha256(path)})

    def snapshot():
        for _ in range(150):
            try:
                value = json.loads(telemetry.read_text(encoding="utf-8"))
                if "playerPosition" in value and "cameraYaw" in value and "frame" in value:
                    return value
            except (FileNotFoundError, PermissionError, json.JSONDecodeError):
                pass
            time.sleep(0.1)
        raise RuntimeError("Read-only telemetry is unavailable or incomplete")

    def key(code, pressed):
        scan = user32.MapVirtualKeyW(code, 0)
        user32.keybd_event(code, scan, 8 if pressed else 10, 0)
        if pressed:
            held.add(code)
        else:
            held.discard(code)

    def hold(code, seconds, shift=False):
        focus()
        if shift:
            key(0xA0, True)
        key(code, True)
        time.sleep(seconds)
        key(code, False)
        if shift:
            key(0xA0, False)
        time.sleep(0.28)

    def tap(code):
        focus()
        key(code, True)
        time.sleep(0.12)
        key(code, False)
        time.sleep(0.28)

    def mouse(dx, dy):
        focus()
        user32.mouse_event(0x0001, dx, dy, 0, 0)
        time.sleep(0.35)

    def sample_frames():
        while not stop_sampling.wait(0.2):
            try:
                current = snapshot()
                fps = float(current["fps"])
                if fps > 0:
                    frame_times.append(1000.0 / fps)
            except (RuntimeError, KeyError, TypeError, ValueError):
                pass

    try:
        process_started = time.monotonic()
        process = subprocess.Popen([
            str(launcher), "-blackwood-telemetry", str(telemetry),
            "-screen-width", "1280", "-screen-height", "720", "-screen-fullscreen", "0",
        ], cwd=str(launcher.parent))
        report["pid"] = process.pid
        deadline = time.monotonic() + 35
        while hwnd is None and time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Player exited before window creation: {process.returncode}")
            hwnd = find_window()
            time.sleep(0.15)
        if hwnd is None:
            raise RuntimeError("No process-owned game window appeared")
        report["window"] = int(hwnd)
        user32.ShowWindow(hwnd, 9)
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 3)
        first = snapshot()
        report["performance"] = {"startup_seconds": round(time.monotonic() - process_started, 3)}
        time.sleep(5)
        sample_thread = threading.Thread(target=sample_frames, daemon=True)
        sample_thread.start()
        hwnd = find_window() or hwnd
        report["window"] = int(hwnd)
        focus()
        deadline = time.monotonic() + 10
        while snapshot()["frame"] <= first["frame"] and time.monotonic() < deadline:
            time.sleep(0.1)
        capture("01-fresh-launch.png")
        initial = snapshot()
        report["actions"].append("fresh launch")

        hold(0x57, 1.0)
        moved = snapshot()
        check(report, "walk forward", position(initial), position(moved), position(moved)["z"] - position(initial)["z"] > 1.4, "W moves player forward")
        capture("02-walk.png")
        report["actions"].append("W 1.0s")

        hold(0x57, 1.1, shift=True)
        running = snapshot()
        check(report, "run forward", position(moved), position(running), position(running)["z"] - position(moved)["z"] > 3.4, "Shift+W covers running distance")
        capture("03-run.png")
        report["actions"].append("Shift+W 1.1s")

        hold(0x44, 0.7)
        strafed = snapshot()
        check(report, "camera-relative strafe", position(running), position(strafed), position(strafed)["x"] - position(running)["x"] > 0.9, "D moves along camera right")
        capture("04-strafe.png")

        hold(0x53, 0.6)
        backed = snapshot()
        check(report, "walk backward", position(strafed), position(backed), position(strafed)["z"] - position(backed)["z"] > 0.8, "S reverses forward movement")

        mouse(120, 0)
        turned = snapshot()
        yaw_change = angle_delta(backed["cameraYaw"], turned["cameraYaw"])
        check(report, "continuous mouse camera", {"yaw": backed["cameraYaw"]}, {"yaw": turned["cameraYaw"]}, abs(yaw_change) > 5.0, "relative mouse input changes camera yaw")
        capture("05-mouse-camera.png")
        mouse(-120, 0)

        hold(0x53, 1.1)
        aligned = snapshot()
        hold(0x44, 2.2)
        dining = snapshot()
        check(report, "enter dining room", {"position": position(aligned), "room": aligned["room"]}, {"position": position(dining), "room": dining["room"]}, dining["room"] == "dining" and position(dining)["x"] > 6.05, "physical doorway traversal into dining")
        capture("06-dining-transition.png")
        report["actions"].append("S alignment then D through east doorway")

        hold(0x41, 2.2)
        hall = snapshot()
        check(report, "return to hall", position(dining), position(hall), hall["room"] == "hall" and position(hall)["x"] < 5.8, "return through the same doorway")
        hold(0x53, 2.0)
        hold(0x41, 3.0)
        stair_start = snapshot()
        hold(0x57, 2.2)
        stair_top = snapshot()
        check(report, "traverse stairs", position(stair_start), position(stair_top), position(stair_top)["y"] - position(stair_start)["y"] > 1.0 and position(stair_top)["z"] > position(stair_start)["z"], "physical stair ascent changes height")
        capture("07-stair-traversal.png")
        report["actions"].append("approach staircase and W ascent")

        tap(0x1B)
        released = snapshot()
        check(report, "release cursor", {"cursorLocked": stair_top["cursorLocked"]}, {"cursorLocked": released["cursorLocked"]}, not released["cursorLocked"], "Escape releases mouse capture")
        capture("08-cursor-released.png")
        report["process_running_after_input"] = process.poll() is None
        if not report["process_running_after_input"]:
            raise RuntimeError("Player exited before acceptance completed")
        report["status"] = "passed"
    except Exception as error:
        report["status"] = "failed"
        report["errors"].append(f"{type(error).__name__}: {error}")
        if hwnd is not None:
            try:
                capture("failure.png")
            except Exception as capture_error:
                report["errors"].append(f"failure screenshot: {capture_error}")
    finally:
        stop_sampling.set()
        if sample_thread is not None:
            sample_thread.join(timeout=2)
        if frame_times:
            mean_frame_time = sum(frame_times) / len(frame_times)
            report["performance"].update({
                "sample_count": len(frame_times),
                "average_fps": round(1000.0 / mean_frame_time, 3),
                "p95_frame_time_ms": round(percentile(frame_times, 0.95), 3),
                "p99_frame_time_ms": round(percentile(frame_times, 0.99), 3),
                "worst_frame_time_ms": round(max(frame_times), 3),
                "measurement_scope": "0.2-second read-only telemetry samples during the physical route after initial scene stabilization; not a complete per-frame capture",
            })
        if process is not None and process.poll() is None and "performance" in report:
            try:
                peak = subprocess.check_output([
                    "powershell.exe", "-NoProfile", "-Command",
                    f"(Get-Process -Id {process.pid}).PeakWorkingSet64",
                ], text=True, timeout=5)
                report["performance"]["peak_working_set_bytes"] = int(peak.strip())
            except (subprocess.SubprocessError, ValueError) as memory_error:
                report["performance"]["memory_error"] = str(memory_error)
        for code in list(held):
            try:
                key(code, False)
            except Exception:
                pass
        if process is not None:
            if process.poll() is None and hwnd is not None:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
                report["errors"].append("Owned player required termination after WM_CLOSE")
                report["status"] = "failed"
            report["exit_code"] = process.returncode
        if report["errors"] and report["status"] == "passed":
            report["status"] = "failed"
        (evidence / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "assertions": len(report["assertions"]), "errors": report["errors"], "exit_code": report.get("exit_code")}))
    return 0 if report["status"] == "passed" and report.get("exit_code") == 0 and not report["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
