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


def pause_menu_main_menu_click(width, height):
    return round(width * 640 / 1280), round(height * 390 / 720)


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
    assert pause_menu_main_menu_click(1280, 720) == (640, 390)
    assert pause_menu_main_menu_click(800, 600) == (400, 325)
    assert pause_menu_main_menu_click(1024, 768) == (512, 416)
    print("harness_self_test_pass")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--title", default="Blackwood House")
    parser.add_argument("--quality", choices=("Low", "Medium", "High"), default="Medium")
    parser.add_argument("--chapter-route", action="store_true", help="Exercise the service-bell chapter instead of the key unlock")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--video", action="store_true", help="Record the process-owned game window to gameplay.mp4")
    parser.add_argument("--video-fps", type=int, default=8)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.video_fps <= 0:
        parser.error("--video-fps must be positive")
    if args.width <= 0 or args.height <= 0:
        parser.error("--width and --height must be positive")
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
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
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
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    package_files = sorted(path for path in launcher.parent.rglob("*") if path.is_file())
    package_digest = hashlib.sha256()
    for path in package_files:
        relative = path.relative_to(launcher.parent).as_posix()
        package_digest.update(f"{relative}\0{sha256(path)}\n".encode("utf-8"))

    report = {
        "task_id": "C-PHYSICAL-001",
        "status": "running",
        "launcher": str(launcher),
        "launcher_sha256": sha256(launcher),
        "package_tree_sha256": package_digest.hexdigest(),
        "package_file_count": len(package_files),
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
    game_assembly = launcher.parent / "BlackwoodHouse_Data" / "Managed" / "BlackwoodHouse.dll"
    if game_assembly.is_file():
        report["game_assembly_sha256"] = sha256(game_assembly)
    process = None
    hwnd = None
    held = set()
    process_started = None
    sample_thread = None
    stop_sampling = threading.Event()
    frame_times = []
    video_thread = None
    stop_video = threading.Event()
    video_errors = []
    video_started = 0.0
    video_finished = 0.0
    video_frame_count = 0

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
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.1)
            if user32.GetForegroundWindow() == hwnd:
                return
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

    def capture_client(path):
        focus()
        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        top_left = wintypes.POINT(0, 0)
        if not user32.ClientToScreen(hwnd, ctypes.byref(top_left)):
            raise ctypes.WinError(ctypes.get_last_error())
        bounds = (top_left.x, top_left.y, top_left.x + rect.right, top_left.y + rect.bottom)
        ImageGrab.grab(bbox=bounds, all_screens=True).save(path)
        return bounds

    def capture(name):
        path = evidence / name
        bounds = capture_client(path)
        report["screenshots"].append({"file": name, "bounds": bounds, "sha256": sha256(path)})

    def record_video():
        nonlocal video_started, video_finished, video_frame_count
        frames = evidence / "video-frames"
        interval = 1.0 / args.video_fps
        next_frame = video_started = time.monotonic()
        try:
            while not stop_video.is_set():
                next_frame += interval
                capture_client(frames / f"{video_frame_count:06d}.jpg")
                video_frame_count += 1
                stop_video.wait(max(0.0, next_frame - time.monotonic()))
        except Exception as error:
            video_errors.append(f"{type(error).__name__}: {error}")
        finally:
            video_finished = time.monotonic()

    def start_video():
        nonlocal video_thread
        if not args.video:
            return
        (evidence / "video-frames").mkdir(parents=True, exist_ok=True)
        (evidence / "gameplay.mp4").unlink(missing_ok=True)
        video_thread = threading.Thread(target=record_video, daemon=True)
        video_thread.start()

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

    def hold_until(code, predicate, shift=False, timeout=8.0):
        focus()
        if shift:
            key(0xA0, True)
        key(code, True)
        result = snapshot()
        started = time.monotonic()
        try:
            while time.monotonic() - started < timeout:
                result = snapshot()
                if predicate(result):
                    break
                time.sleep(0.1)
        finally:
            key(code, False)
            if shift:
                key(0xA0, False)
        time.sleep(0.28)
        return result

    def wait_for(predicate, timeout=10.0):
        result = snapshot()
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            if predicate(result):
                return result
            time.sleep(0.1)
            result = snapshot()
        return result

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

    def right_down():
        focus()
        user32.mouse_event(0x0008, 0, 0, 0, 0)
        time.sleep(0.35)

    def right_up():
        focus()
        user32.mouse_event(0x0010, 0, 0, 0, 0)
        time.sleep(0.2)

    def left_click():
        focus()
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.12)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.28)

    def click_client(x, y):
        focus()
        point = wintypes.POINT(x, y)
        if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        user32.SetCursorPos(point.x, point.y)
        left_click()

    def aim_at_enemy():
        for _ in range(10):
            current = snapshot()
            enemy_position = current["enemyPosition"]
            camera_position = current["cameraPosition"]
            dx = enemy_position["x"] - camera_position["x"]
            dz = enemy_position["z"] - camera_position["z"]
            horizontal = math.sqrt(dx * dx + dz * dz)
            if horizontal < 0.05:
                return
            desired_yaw = math.degrees(math.atan2(dx, dz)) % 360.0
            target_height = enemy_position["y"] + 1.3
            pivot_height = camera_position["y"]
            desired_pitch = math.degrees(math.atan2(pivot_height - target_height, horizontal))
            yaw_delta = angle_delta(current["cameraYaw"], desired_yaw)
            pitch_delta = desired_pitch - current["cameraPitch"]
            sensitivity = 0.11 * 0.65
            move_x = max(-60, min(60, round(yaw_delta / sensitivity)))
            move_y = max(-60, min(60, round(pitch_delta / sensitivity)))
            if move_x == 0 and move_y == 0:
                return
            mouse(move_x, move_y)

    def restore_forward_camera():
        current = snapshot()
        for _ in range(40):
            current = snapshot()
            yaw_delta = angle_delta(current["cameraYaw"], 0.0)
            pitch_delta = 12.0 - current["cameraPitch"]
            if abs(yaw_delta) < 0.2 and abs(pitch_delta) < 0.2:
                return
            sensitivity = 0.11
            move_x = max(-240, min(240, round(yaw_delta / sensitivity)))
            move_y = max(-240, min(240, round(pitch_delta / sensitivity)))
            mouse(move_x, move_y)
        raise AssertionError(f"camera did not restore: yaw={current['cameraYaw']}, pitch={current['cameraPitch']}")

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
        report["resolution"] = {"width": args.width, "height": args.height}
        report["route"] = "service-bell-chapter" if args.chapter_route else "dining-key-baseline"
        process_started = time.monotonic()
        process = subprocess.Popen([
            str(launcher), "-blackwood-telemetry", str(telemetry),
            "-blackwood-save-dir", str(evidence / "save"),
            "-blackwood-quality", args.quality,
            "-screen-width", str(args.width), "-screen-height", str(args.height), "-screen-fullscreen", "0",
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
        report["performance"] = {"startup_seconds": round(time.monotonic() - process_started, 3), "measurement_profile": args.quality}
        time.sleep(5)
        sample_thread = threading.Thread(target=sample_frames, daemon=True)
        sample_thread.start()
        hwnd = find_window() or hwnd
        report["window"] = int(hwnd)
        focus()
        menu = snapshot()
        check(report, "main menu shown on fresh launch", {"mainMenuOpen": True}, {"mainMenuOpen": menu["mainMenuOpen"], "canContinue": menu["canContinue"]}, menu["mainMenuOpen"] and not menu["canContinue"], "fresh save directory opens at title menu without Continue")
        capture("00-main-menu.png")
        tap(0x0D)
        started = wait_for(lambda current: not current["mainMenuOpen"], timeout=20.0)
        check(report, "new game enters gameplay", {"mainMenuOpen": menu["mainMenuOpen"]}, {"mainMenuOpen": started["mainMenuOpen"], "cursorLocked": started["cursorLocked"]}, not started["mainMenuOpen"] and started["cursorLocked"], "Enter starts New Game and captures the mouse")
        check(report, "startup graphics profile", {"requested": args.quality}, {"actual": started["graphicsProfile"], "renderScale": started["renderScale"]}, started["graphicsProfile"] == args.quality, "command-line graphics profile is applied")
        start_video()
        capture("01-fresh-launch.png")
        initial = snapshot()
        report["actions"].append("main menu -> New Game")

        moved = hold_until(0x57, lambda current: position(current)["z"] - position(initial)["z"] > 1.4)
        check(report, "walk forward", position(initial), position(moved), position(moved)["z"] - position(initial)["z"] > 1.4, "W moves player forward")
        capture("02-walk.png")
        report["actions"].append("W until walk threshold; Shift+W until run threshold")

        running = hold_until(0x57, lambda current: position(current)["z"] - position(moved)["z"] > 3.4, shift=True)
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
        restore_forward_camera()

        hold_until(0x53, lambda current: position(current)["z"] < -2.1, timeout=8.0)
        tap(0x45)
        fuse = snapshot()
        check(report, "collect hall fuse", {"inventoryCount": 0, "fuseOwned": False}, {"inventoryCount": fuse["inventoryCount"], "fuseOwned": fuse["fuseOwned"]}, fuse["fuseOwned"] and fuse["inventoryCount"] >= 1, "physical E pickup adds the fuse to inventory")
        capture("05-fuse-pickup.png")

        tap(0x09)
        inventory = snapshot()
        check(report, "open limited inventory", {"inventoryOpen": fuse["inventoryOpen"]}, {"inventoryOpen": inventory["inventoryOpen"], "slots": inventory["inventorySlots"]}, inventory["inventoryOpen"] and len(inventory["inventorySlots"]) == 6, "Tab opens the six-slot inventory")
        hold(0x57, 0.35)
        left_click()
        inventory_blocked = snapshot()
        check(report, "inventory blocks gameplay", {"position": position(inventory), "shots": inventory["shots"]}, {"position": position(inventory_blocked), "shots": inventory_blocked["shots"]}, position(inventory_blocked) == position(inventory) and inventory_blocked["shots"] == inventory["shots"], "W and LMB do not move or fire while inventory is open")
        capture("05-inventory.png")
        tap(0x09)
        inventory_closed = snapshot()
        check(report, "close inventory", {"inventoryOpen": inventory["inventoryOpen"]}, {"inventoryOpen": inventory_closed["inventoryOpen"]}, not inventory_closed["inventoryOpen"], "Tab closes inventory and restores gameplay input")

        hold_until(0x57, lambda current: position(current)["z"] > 2.7, timeout=10.0)
        ammo_approach = snapshot()
        if position(ammo_approach)["x"] > 2.75:
            hold_until(0x41, lambda current: position(current)["x"] < 2.75, timeout=8.0)
        elif position(ammo_approach)["x"] < 2.05:
            hold_until(0x44, lambda current: position(current)["x"] > 2.05, timeout=8.0)
        tap(0x45)
        ammo_pickup = snapshot()
        check(report, "collect ammunition box", {"inventoryCount": inventory_closed["inventoryCount"]}, {"inventoryCount": ammo_pickup["inventoryCount"], "slots": ammo_pickup["inventorySlots"]}, ammo_pickup["inventoryCount"] == inventory_closed["inventoryCount"] + 1 and "Ammunition" in ammo_pickup["inventorySlots"], "physical E pickup adds an ammunition box to inventory")
        tap(0x09)
        tap(0x32)
        tap(0x45)
        ammo_banked = snapshot()
        check(report, "bank ammunition with full magazine", {"ammo": inventory_closed["ammo"], "reserveAmmo": inventory_closed["reserveAmmo"], "inventoryCount": ammo_pickup["inventoryCount"]}, {"ammo": ammo_banked["ammo"], "reserveAmmo": ammo_banked["reserveAmmo"], "inventoryCount": ammo_banked["inventoryCount"], "fuseOwned": ammo_banked["fuseOwned"]}, ammo_banked["ammo"] == inventory_closed["ammo"] and ammo_banked["reserveAmmo"] == inventory_closed["reserveAmmo"] + 8 and ammo_banked["inventoryCount"] == ammo_pickup["inventoryCount"] - 1 and ammo_banked["fuseOwned"], "using an ammo box banks eight reserve rounds without changing a full magazine")
        capture("05-ammo-banked.png")
        tap(0x09)

        hold_until(0x57, lambda current: position(current)["z"] > 1.6, timeout=10.0)
        hold_until(0x44, lambda current: position(current)["x"] > 4.6, timeout=10.0)
        tap(0x45)
        relay = snapshot()
        check(report, "install fuse and unlock dining", {"fuseOwned": fuse["fuseOwned"], "powered": fuse["powered"]}, {"fuseOwned": relay["fuseOwned"], "powered": relay["powered"], "diningDoorUnlocked": relay["diningDoorUnlocked"]}, relay["powered"] and relay["diningDoorUnlocked"] and not relay["fuseOwned"], "physical relay interaction consumes fuse and unlocks the east gate")
        capture("05-relay-powered.png")
        report["actions"].append("E fuse and ammo pickups, Tab inventory, ammo banking, E relay installation")

        if args.chapter_route:
            hold_until(0x57, lambda current: position(current)["z"] > 3.55, timeout=8.0)
            tap(0x45)
            register = snapshot()
            check(report, "read powered service register", {"powered": relay["powered"], "registerRead": False}, {"registerRead": register["registerRead"], "serviceRouteOpen": register["serviceRouteOpen"]}, register["registerRead"] and not register["serviceRouteOpen"], "E reads the powered SERVICE 03 register without opening the route")
            capture("05-service-register.png")
            report["actions"].append("powered hall service register discovery")

        aligned = hold_until(0x53, lambda current: position(current)["z"] <= 0.0, timeout=8.0)
        dining = hold_until(0x44, lambda current: current["room"] == "dining" and position(current)["x"] > 6.05, timeout=10.0)
        check(report, "enter dining room", {"position": position(aligned), "room": aligned["room"]}, {"position": position(dining), "room": dining["room"]}, dining["room"] == "dining" and position(dining)["x"] > 6.05, "physical doorway traversal into dining")
        capture("06-dining-transition.png")
        report["actions"].append("S alignment then D through east doorway")

        right_down()
        aiming = snapshot()
        check(report, "shoulder aiming", {"aiming": aiming["aiming"], "fov": aiming["cameraFov"]}, {"aiming": aiming["aiming"], "fov": aiming["cameraFov"]}, aiming["aiming"] and aiming["cameraFov"] < 55.0, "RMB enters reduced-FOV shoulder aim")
        combat_start = snapshot()
        aim_at_enemy()
        capture("06-enemy-encounter.png")
        after_shots = combat_start
        for _ in range(2):
            aim_at_enemy()
            left_click()
            after_shots = snapshot()
        shots_delta = after_shots["shots"] - combat_start["shots"]
        check(report, "weapon fire consumes ammunition", {"ammo": combat_start["ammo"], "shots": combat_start["shots"]}, {"ammo": after_shots["ammo"], "shots": after_shots["shots"]}, shots_delta == 2 and after_shots["ammo"] == combat_start["ammo"] - shots_delta, "physical shots decrement ammunition consistently")
        right_up()
        tap(0x52)
        time.sleep(1.3)
        pre_death_reload = snapshot()
        expected_transfer = min(combat_start["magazineCapacity"] - after_shots["ammo"], combat_start["reserveAmmo"])
        check(report, "reload restores ammunition", {"ammo": after_shots["ammo"], "reserveAmmo": after_shots["reserveAmmo"], "reloading": after_shots["reloading"]}, {"ammo": pre_death_reload["ammo"], "reserveAmmo": pre_death_reload["reserveAmmo"], "reloading": pre_death_reload["reloading"]}, pre_death_reload["ammo"] == after_shots["ammo"] + expected_transfer and pre_death_reload["reserveAmmo"] == combat_start["reserveAmmo"] - expected_transfer and not pre_death_reload["reloading"], "R completes timed reload using finite reserve rounds")
        restore_forward_camera()
        tap(0x74)
        retry_checkpoint = snapshot()
        save_file = evidence / "save" / "progression.sav"
        check(report, "save combat checkpoint", {"saveGeneration": pre_death_reload["saveGeneration"]}, {"saveGeneration": retry_checkpoint["saveGeneration"], "room": retry_checkpoint["room"]}, retry_checkpoint["saveGeneration"] > 0 and retry_checkpoint["room"] == "dining" and save_file.is_file(), "F5 writes a checkpoint before the death test")
        capture("08-checkpoint-saved.png")

        death = wait_for(lambda current: current["deathScreenOpen"], timeout=45.0)
        check(report, "enemy damage opens death screen", {"health": retry_checkpoint["health"], "deathScreenOpen": False}, {"health": death["health"], "deathScreenOpen": death["deathScreenOpen"]}, death["health"] == 0 and death["deathScreenOpen"], "real enemy damage produces the death/retry screen")
        capture("07-death.png")
        tap(0x52)
        retried = wait_for(lambda current: not current["deathScreenOpen"] and current["health"] > 0, timeout=20.0)
        retry_position_error = max(abs(position(retried)[axis] - position(retry_checkpoint)[axis]) for axis in ("x", "y", "z"))
        saved_health = save_file.read_bytes()[29]
        restored_health = 0 < retried["health"] <= saved_health
        check(report, "retry restores combat checkpoint", {"health": death["health"], "deathScreenOpen": death["deathScreenOpen"]}, {"health": retried["health"], "checkpointHealth": retry_checkpoint["health"], "savedHealth": saved_health, "deathScreenOpen": retried["deathScreenOpen"], "room": retried["room"], "positionError": retry_position_error, "saveGeneration": retried["saveGeneration"], "checkpointGeneration": retry_checkpoint["saveGeneration"], "ammo": retried["ammo"], "checkpointAmmo": retry_checkpoint["ammo"], "reserveAmmo": retried["reserveAmmo"], "checkpointReserveAmmo": retry_checkpoint["reserveAmmo"]}, saved_health > 0 and restored_health and retried["room"] == "dining" and retry_position_error < 0.2 and retried["saveGeneration"] == retry_checkpoint["saveGeneration"] and retried["ammo"] == retry_checkpoint["ammo"] and retried["reserveAmmo"] == retry_checkpoint["reserveAmmo"], "R retries from the actual checkpoint and restores the player; a living steward may deal immediate post-retry damage")
        capture("07-retried.png")
        right_down()

        combat_start = snapshot()
        after_shots = combat_start
        for _ in range(0 if args.chapter_route else 6):
            aim_at_enemy()
            left_click()
            after_shots = snapshot()
            if after_shots["enemyHealth"] == 0:
                break
        shots_delta = after_shots["shots"] - combat_start["shots"]
        check(report, "steward preserved for investigation" if args.chapter_route else "enemy defeated by hitscan fire", {"health": combat_start["enemyHealth"]}, {"health": after_shots["enemyHealth"], "state": after_shots["enemyState"]}, after_shots["enemyHealth"] > 0 if args.chapter_route else after_shots["enemyHealth"] == 0, "chapter route preserves the steward; baseline aimed shots defeat it")
        capture("07-combat.png")
        right_up()
        tap(0x52)
        time.sleep(1.3)
        reloaded = snapshot()
        expected_transfer = min(combat_start["magazineCapacity"] - after_shots["ammo"], combat_start["reserveAmmo"])
        check(report, "reload after retry", {"ammo": after_shots["ammo"], "reserveAmmo": after_shots["reserveAmmo"]}, {"ammo": reloaded["ammo"], "reserveAmmo": reloaded["reserveAmmo"]}, reloaded["ammo"] == after_shots["ammo"] + expected_transfer and reloaded["reserveAmmo"] == combat_start["reserveAmmo"] - expected_transfer and not reloaded["reloading"], "finite reserve reload works after death and retry")
        capture("08-reload.png")
        report["actions"].append("fire, save, die, retry, defeat enemy and reload")
        restore_forward_camera()

        hold_until(0x44, lambda current: position(current)["x"] > 7.7, timeout=8.0)
        hold_until(0x57, lambda current: position(current)["z"] > 2.0, timeout=8.0)
        tap(0x45)
        dining_key = snapshot()
        check(report, "collect dining key", {"safeRoomUnlocked": False}, {"slots": dining_key["inventorySlots"], "safeRoomUnlocked": dining_key["safeRoomUnlocked"]}, "Key" in dining_key["inventorySlots"] and not dining_key["safeRoomUnlocked"], "physical E pickup adds the dining key without unlocking the safe room")
        capture("06-dining-key.png")
        tap(0x74)
        saved = snapshot()
        check(report, "save east-room checkpoint", {"saveGeneration": retry_checkpoint["saveGeneration"]}, {"saveGeneration": saved["saveGeneration"], "room": saved["room"], "powered": saved["powered"], "slots": saved["inventorySlots"]}, saved["saveGeneration"] > retry_checkpoint["saveGeneration"] and saved["room"] == "dining" and saved["powered"] and "Key" in saved["inventorySlots"] and save_file.is_file(), "F5 writes the powered dining checkpoint including the key")
        report["save_file_sha256"] = sha256(save_file)
        capture("08-checkpoint-saved.png")

        hold_until(0x53, lambda current: position(current)["z"] <= 0.0, timeout=8.0)
        hall = hold_until(0x41, lambda current: current["room"] == "hall" and position(current)["x"] < 5.8, timeout=10.0, shift=args.chapter_route)
        check(report, "return to hall", position(dining), position(hall), hall["room"] == "hall" and position(hall)["x"] < 5.8, "return through the same doorway")

        tap(0x78)
        restored = snapshot()
        position_error = max(abs(position(restored)[axis] - position(saved)[axis]) for axis in ("x", "y", "z"))
        check(report, "load restores east-room checkpoint", {"position": position(hall), "room": hall["room"]}, {"position": position(restored), "room": restored["room"], "saveGeneration": restored["saveGeneration"]}, restored["room"] == "dining" and position_error < 0.2 and restored["saveGeneration"] == saved["saveGeneration"] and restored["powered"] and restored["ammo"] == saved["ammo"] and restored["reserveAmmo"] == saved["reserveAmmo"] and not restored["lastSaveError"], "F9 restores saved position, progression and resources after moving away")
        capture("08-checkpoint-restored.png")
        restore_forward_camera()
        hold_until(0x53, lambda current: position(current)["z"] <= 0.0, timeout=8.0)
        hall = hold_until(0x41, lambda current: current["room"] == "hall" and position(current)["x"] < 5.8, timeout=10.0, shift=args.chapter_route)
        check(report, "leave restored checkpoint", position(restored), position(hall), hall["room"] == "hall" and position(hall)["x"] < 5.8, "physical movement works after checkpoint restoration")

        hold_until(0x53, lambda current: position(current)["z"] < -4.2, timeout=8.0)
        hold_until(0x41, lambda current: position(current)["x"] < -4.3, timeout=10.0)
        stair_start = snapshot()
        check(report, "stair approach", position(hall), position(stair_start), position(stair_start)["x"] < -4.3 and position(stair_start)["z"] < -4.2, "physical approach reaches the staircase bottom")
        stair_top = hold_until(0x57, lambda current: position(current)["y"] - position(stair_start)["y"] > 1.0 and position(current)["z"] > position(stair_start)["z"], timeout=12.0)
        check(report, "traverse stairs", position(stair_start), position(stair_top), position(stair_top)["y"] - position(stair_start)["y"] > 1.0 and position(stair_top)["z"] > position(stair_start)["z"], "physical stair ascent changes height")
        capture("09-stair-traversal.png")
        report["actions"].append("approach staircase and W ascent")

        hold_until(0x57, lambda current: position(current)["y"] > 2.75 and position(current)["z"] > 1.6, timeout=15.0)
        study = hold_until(0x41, lambda current: current["room"] == "study" and position(current)["x"] < -7.4, timeout=15.0)
        check(report, "enter upper study", position(stair_top), {"position": position(study), "room": study["room"], "movementInput": study["movementInput"], "collisionFlags": study["collisionFlags"], "collisionObject": study["collisionObject"], "collisionNormal": study["collisionNormal"], "velocity": study["velocity"]}, study["room"] == "study" and position(study)["y"] > 2.75, "physical stairs and upper doorway reach the study")
        mouse(-120, 0)
        capture("09-study.png")
        restore_forward_camera()
        if args.chapter_route:
            hold_until(0x41, lambda current: position(current)["x"] < -9.0, timeout=8.0)
            hold_until(0x57, lambda current: position(current)["z"] > 1.95, timeout=8.0)
            tap(0x45)
            ledger = snapshot()
            check(report, "read displaced study ledger", {"ledgerRead": False}, {"ledgerRead": ledger["ledgerRead"], "serviceRouteOpen": ledger["serviceRouteOpen"]}, ledger["ledgerRead"] and not ledger["serviceRouteOpen"], "E reads line III from the displaced study ledger")
            capture("09-displaced-ledger.png")
            report["actions"].append("study ledger revisit and line III clue")
        hold_until(0x44, lambda current: position(current)["x"] > -4.5, timeout=8.0)
        hold_until(0x53, lambda current: position(current)["z"] < -4.2 and position(current)["y"] < 1.0, timeout=20.0)
        hold_until(0x44, lambda current: position(current)["x"] > -0.4, timeout=15.0)
        storage = hold_until(0x57, lambda current: current["room"] == "storage_room" and position(current)["z"] > 13.4, timeout=20.0)
        check(report, "enter storage room", position(study), {"position": position(storage), "room": storage["room"]}, storage["room"] == "storage_room" and position(storage)["z"] > 13.4, "physical corridor traversal reaches storage")
        capture("09-storage.png")

        hold_until(0x57, lambda current: position(current)["z"] > 15.5, timeout=10.0)
        if args.chapter_route:
            hold_until(0x41, lambda current: position(current)["x"] < -1.9, timeout=10.0)
            tap(0x45)
            service = snapshot()
            check(report, "pull storage service line III", {"ledgerRead": ledger["ledgerRead"], "serviceRouteOpen": False}, {"serviceRouteOpen": service["serviceRouteOpen"], "safeRoomUnlocked": service["safeRoomUnlocked"], "diningKeyUsed": service["diningKeyUsed"], "slots": service["inventorySlots"], "enemyStep": service["enemyInvestigationStep"]}, service["serviceRouteOpen"] and service["safeRoomUnlocked"] and not service["diningKeyUsed"] and "Key" in service["inventorySlots"] and service["enemyAlive"] and service["enemyInvestigationStep"] > 0, "line III opens the safe route without consuming the key and starts steward investigation")
            capture("09-service-line.png")
            enemy_start = service["enemyPosition"]
            investigated = wait_for(lambda current: current["enemyInvestigationStep"] != service["enemyInvestigationStep"] or max(abs(current["enemyPosition"][axis] - enemy_start[axis]) for axis in ("x", "y", "z")) > 0.4, timeout=20.0)
            check(report, "steward physically investigates service bell", {"step": service["enemyInvestigationStep"], "position": enemy_start}, {"step": investigated["enemyInvestigationStep"], "position": investigated["enemyPosition"], "state": investigated["enemyState"]}, investigated["enemyInvestigationStep"] != service["enemyInvestigationStep"] or max(abs(investigated["enemyPosition"][axis] - enemy_start[axis]) for axis in ("x", "y", "z")) > 0.4, "living steward advances along the authored investigation route")
            capture("09-steward-investigation.png")
        else:
            hold_until(0x44, lambda current: position(current)["x"] > 3.1, timeout=10.0)
            tap(0x45)
            safe_unlocked = snapshot()
            check(report, "unlock safe room with dining key", {"safeRoomUnlocked": False}, {"safeRoomUnlocked": safe_unlocked["safeRoomUnlocked"], "slots": safe_unlocked["inventorySlots"]}, safe_unlocked["safeRoomUnlocked"] and "Key" not in safe_unlocked["inventorySlots"], "physical safe-door interaction consumes the dining key and opens the gate")
        safe = hold_until(0x44, lambda current: current["room"] == "safe_room" and position(current)["x"] > (3.5 if args.chapter_route else 3.55), timeout=10.0, shift=args.chapter_route)
        check(report, "enter safe room", position(storage), {"position": position(safe), "room": safe["room"]}, safe["room"] == "safe_room" and position(safe)["x"] > (3.5 if args.chapter_route else 3.55), "physical movement through unlocked safe-room gate; the chapter clock may stop movement at entry")
        if args.chapter_route:
            clock_entry = snapshot()
            check(report, "safe-room clock starts and checkpoints", {"saveGeneration": saved["saveGeneration"], "clockAnswered": False}, {"clockPlaying": clock_entry["clockPlaying"], "saveGeneration": clock_entry["saveGeneration"], "serviceRouteOpen": clock_entry["serviceRouteOpen"]}, clock_entry["clockPlaying"] and clock_entry["saveGeneration"] > saved["saveGeneration"] and clock_entry["serviceRouteOpen"], "entering through service line III starts the clock and automatic safe checkpoint")
            capture("10-safe-room-clock.png")
            tap(0x45)
            safe_saved = wait_for(lambda current: current["clockAnswered"] and not current["clockPlaying"], timeout=10.0)
            check(report, "skip clock and persist answer", {"clockPlaying": clock_entry["clockPlaying"]}, {"clockAnswered": safe_saved["clockAnswered"], "clockPlaying": safe_saved["clockPlaying"], "saveGeneration": safe_saved["saveGeneration"]}, safe_saved["clockAnswered"] and not safe_saved["clockPlaying"] and safe_saved["saveGeneration"] > clock_entry["saveGeneration"], "E skips the payoff and saves ClockAnswered in the v4 checkpoint")
            capture("10-clock-answered.png")
            report["actions"].append("storage line III, steward investigation, safe clock skip and automatic v4 saves")
        else:
            tap(0x74)
            safe_saved = snapshot()
            check(report, "save safe-room checkpoint", {"saveGeneration": saved["saveGeneration"]}, {"saveGeneration": safe_saved["saveGeneration"], "room": safe_saved["room"], "safeRoomUnlocked": safe_saved["safeRoomUnlocked"]}, safe_saved["saveGeneration"] > saved["saveGeneration"] and safe_saved["room"] == "safe_room" and safe_saved["safeRoomUnlocked"], "F5 saves the valid unlocked safe-room checkpoint")
            report["actions"].append("upper study, storage, safe-room key unlock and save")
        report["save_file_sha256"] = sha256(save_file)
        capture("10-safe-room.png")

        tap(0x1B)
        released = snapshot()
        check(report, "pause releases cursor", {"cursorLocked": stair_top["cursorLocked"], "paused": stair_top["paused"]}, {"cursorLocked": released["cursorLocked"], "paused": released["paused"]}, released["paused"] and not released["cursorLocked"], "Escape pauses gameplay and releases mouse capture")
        hold(0x57, 0.35)
        pause_blocked = snapshot()
        check(report, "pause blocks movement", position(released), position(pause_blocked), position(pause_blocked) == position(released), "W does not move the player while paused")
        capture("10-paused.png")
        tap(0x1B)
        resumed = snapshot()
        check(report, "resume gameplay", {"paused": released["paused"], "cursorLocked": released["cursorLocked"]}, {"paused": resumed["paused"], "cursorLocked": resumed["cursorLocked"]}, not resumed["paused"] and resumed["cursorLocked"], "second Escape resumes gameplay and recaptures the mouse")
        capture("10-resumed.png")

        tap(0x1B)
        click_client(*pause_menu_main_menu_click(args.width, args.height))
        title = wait_for(lambda current: current["mainMenuOpen"], timeout=10.0)
        check(report, "return to main menu", {"paused": resumed["paused"]}, {"mainMenuOpen": title["mainMenuOpen"], "canContinue": title["canContinue"]}, title["mainMenuOpen"] and title["canContinue"], "pause-menu Main Menu button opens title with Continue available")
        capture("10-title.png")
        tap(0x53)
        tap(0x0D)
        continued = wait_for(lambda current: not current["mainMenuOpen"], timeout=15.0)
        continue_position_error = max(abs(position(continued)[axis] - position(safe_saved)[axis]) for axis in ("x", "y", "z"))
        check(report, "continue loads safe-room checkpoint", {"mainMenuOpen": title["mainMenuOpen"]}, {"mainMenuOpen": continued["mainMenuOpen"], "room": continued["room"], "saveGeneration": continued["saveGeneration"]}, not continued["mainMenuOpen"] and continued["room"] == "safe_room" and continue_position_error < 0.2 and continued["saveGeneration"] == safe_saved["saveGeneration"] and continued["reserveAmmo"] == safe_saved["reserveAmmo"], "Continue restores the safe-room checkpoint from the title menu")
        capture("10-continued.png")
        if args.chapter_route:
            check(report, "continue preserves chapter world changes", {"chapterFlags": safe_saved["chapterFlags"]}, {"chapterFlags": continued["chapterFlags"], "serviceRouteOpen": continued["serviceRouteOpen"], "clockAnswered": continued["clockAnswered"], "clockPlaying": continued["clockPlaying"], "diningKeyUsed": continued["diningKeyUsed"]}, continued["chapterFlags"] == safe_saved["chapterFlags"] and continued["serviceRouteOpen"] and continued["clockAnswered"] and not continued["clockPlaying"] and not continued["diningKeyUsed"], "Continue restores line III and the answered clock without replaying or consuming the key")

        tap(0x70)
        low = snapshot()
        check(report, "low graphics profile", {"graphicsProfile": args.quality}, {"graphicsProfile": low["graphicsProfile"], "renderScale": low["renderScale"], "msaa": low["msaaSampleCount"]}, low["graphicsProfile"] == "Low" and low["renderScale"] < 0.76 and low["msaaSampleCount"] == 1, "F1 applies Low graphics settings")
        capture("10-graphics-low.png")
        tap(0x72)
        high = snapshot()
        check(report, "high graphics profile", {"graphicsProfile": low["graphicsProfile"]}, {"graphicsProfile": high["graphicsProfile"], "msaa": high["msaaSampleCount"], "shadowDistance": high["shadowDistance"]}, high["graphicsProfile"] == "High" and high["msaaSampleCount"] == 2 and high["shadowDistance"] == 70.0, "F3 applies High graphics settings")
        capture("10-graphics-high.png")
        tap(0x71)
        medium = snapshot()
        check(report, "medium graphics profile", {"graphicsProfile": high["graphicsProfile"]}, {"graphicsProfile": medium["graphicsProfile"], "renderScale": medium["renderScale"], "msaa": medium["msaaSampleCount"]}, medium["graphicsProfile"] == "Medium" and medium["renderScale"] == 1.0 and medium["msaaSampleCount"] == 2, "F2 restores the current Medium visual profile")
        report["actions"].append("title Continue and Low/High/Medium profile switching")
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
        stop_video.set()
        if video_thread is not None:
            video_thread.join(timeout=15)
            if video_thread.is_alive():
                video_errors.append("Sequential video capture did not stop within 15 seconds")
        if args.video:
            try:
                if video_errors:
                    raise RuntimeError("; ".join(video_errors))
                frames = sorted((evidence / "video-frames").glob("*.jpg"))
                if len(frames) < 2:
                    raise RuntimeError("Sequential capture produced fewer than two frames")
                from imageio_ffmpeg import get_ffmpeg_exe
                duration = max(0.001, video_finished - video_started)
                capture_fps = len(frames) / duration
                video_path = evidence / "gameplay.mp4"
                with (evidence / "video-ffmpeg.log").open("w", encoding="utf-8") as log:
                    subprocess.run([
                        get_ffmpeg_exe(), "-y", "-framerate", f"{capture_fps:.6f}",
                        "-i", str(evidence / "video-frames" / "%06d.jpg"),
                        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
                        "-pix_fmt", "yuv420p", "-r", "30", "-movflags", "+faststart", str(video_path),
                    ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                        check=True, timeout=120)
                if not video_path.is_file() or video_path.stat().st_size == 0:
                    raise RuntimeError("FFmpeg did not produce gameplay.mp4")
                report["video"] = {
                    "file": video_path.name, "requested_capture_fps": args.video_fps,
                    "average_capture_fps": round(capture_fps, 3), "output_fps": 30,
                    "frame_count": len(frames), "duration_seconds": round(duration, 3),
                    "capture": "sequential focus-verified game-client frames",
                    "sha256": sha256(video_path), "bytes": video_path.stat().st_size,
                }
            except Exception as video_error:
                report["errors"].append(f"video recording: {video_error}")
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
                "recording_active": bool(args.video),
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
