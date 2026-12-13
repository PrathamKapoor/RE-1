"""Real Windows implementation of the acceptance platform protocol.

PrintWindow renders the specific game client into an off-screen bitmap.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import subprocess

from .errors import InputError
from .platform import Platform, WindowInfo

TH32CS_SNAPPROCESS = 0x00000002
SW_RESTORE = 9
SWP_NOMOVE_NOSIZE = 0x0003
HWND_TOP = 0
WM_CLOSE = 0x0010
KEYEVENTF_KEYUP = 0x0002
PW_CLIENTONLY_RENDERFULLCONTENT = 0x0003
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSE_BUTTONS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
    ]


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class KeyboardInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class InputPayload(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class WinInput(ctypes.Structure):
    _fields_ = [("kind", wintypes.DWORD), ("payload", InputPayload)]


class BitmapHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG),
                ("height", wintypes.LONG), ("planes", wintypes.WORD),
                ("bit_count", wintypes.WORD), ("compression", wintypes.DWORD),
                ("image_size", wintypes.DWORD), ("x_pixels_per_meter", wintypes.LONG),
                ("y_pixels_per_meter", wintypes.LONG), ("colors_used", wintypes.DWORD),
                ("important_colors", wintypes.DWORD)]


class Win32Platform(Platform):
    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self.focus_fallbacks = 0
        self._configure()

    def _configure(self):
        u, k = self.user32, self.kernel32
        u.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
        u.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        u.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND,
                                                     wintypes.LPARAM), wintypes.LPARAM]
        u.EnumWindows.restype = wintypes.BOOL
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.BringWindowToTop.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetClientRect.restype = wintypes.BOOL
        u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        u.ClientToScreen.restype = wintypes.BOOL
        u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(WinInput), ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        u.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        u.MapVirtualKeyW.restype = wintypes.UINT
        u.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
        u.PrintWindow.restype = wintypes.BOOL
        g = self.gdi32
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BitmapHeader),
                                       wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wintypes.HANDLE, wintypes.DWORD]
        g.CreateDIBSection.restype = wintypes.HANDLE
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
        g.SelectObject.restype = wintypes.HANDLE
        g.DeleteObject.argtypes = [wintypes.HANDLE]
        g.DeleteObject.restype = wintypes.BOOL
        g.DeleteDC.argtypes = [wintypes.HDC]
        g.DeleteDC.restype = wintypes.BOOL
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                   wintypes.LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32)]
        k.Process32FirstW.restype = wintypes.BOOL
        k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32)]
        k.Process32NextW.restype = wintypes.BOOL

    def set_dpi_awareness(self):
        # -4 == PER_MONITOR_AWARE_V2. ERROR_ACCESS_DENIED means the process is
        # already aware; that is acceptable and keeps physical pixels in sync.
        if not self.user32.SetProcessDpiAwarenessContext(wintypes.HANDLE(-4)):
            error = ctypes.get_last_error()
            if error != 5:
                raise ctypes.WinError(error)

    def create_process(self, argv, cwd, env, log_path):
        with open(log_path, "wb") as console:
            return subprocess.Popen(
                [str(arg) for arg in argv], cwd=str(cwd), env=dict(env),
                stdout=console, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )

    def descendant_pids(self, root_pid: int) -> set[int]:
        snapshot = self.kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        parents: dict[int, int] = {}
        try:
            entry = PROCESSENTRY32()
            entry.dwSize = ctypes.sizeof(entry)
            ok = self.kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while ok:
                parents[entry.th32ProcessID] = entry.th32ParentProcessID
                ok = self.kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            self.kernel32.CloseHandle(snapshot)
        descendants = {int(root_pid)}
        changed = True
        while changed:
            changed = False
            for child, parent in parents.items():
                if parent in descendants and child not in descendants:
                    descendants.add(child)
                    changed = True
        return descendants

    def enum_windows(self):
        found: list[WindowInfo] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _):
            pid = wintypes.DWORD()
            self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            title = ctypes.create_unicode_buffer(512)
            self.user32.GetWindowTextW(hwnd, title, len(title))
            found.append(WindowInfo(hwnd=int(hwnd), title=title.value,
                                    visible=bool(self.user32.IsWindowVisible(hwnd)),
                                    pid=pid.value))
            return True

        self.user32.EnumWindows(visit, 0)
        return found

    def is_window_visible(self, hwnd: int) -> bool:
        return bool(self.user32.IsWindowVisible(wintypes.HWND(hwnd)))

    def foreground_hwnd(self):
        return self.user32.GetForegroundWindow()

    def set_foreground(self, hwnd: int) -> bool:
        handle = wintypes.HWND(hwnd)
        if self.user32.SetForegroundWindow(handle):
            return True
        # A benign physical Alt event permits this process to request foreground
        # activation under Windows foreground-lock rules. Focus is still measured.
        self.focus_fallbacks += 1
        self.send_key(0x12, True)
        try:
            self.user32.SetForegroundWindow(handle)
        finally:
            self.send_key(0x12, False)
        return self.foreground_hwnd() == hwnd

    def show_window(self, hwnd: int):
        self.user32.ShowWindow(wintypes.HWND(hwnd), SW_RESTORE)

    def bring_to_front(self, hwnd: int):
        handle = wintypes.HWND(hwnd)
        self.user32.BringWindowToTop(handle)
        self.user32.SetWindowPos(handle, wintypes.HWND(HWND_TOP), 0, 0, 0, 0,
                                 SWP_NOMOVE_NOSIZE)

    def get_client_bounds(self, hwnd: int) -> tuple[int, int, int, int]:
        handle = wintypes.HWND(hwnd)
        client = wintypes.RECT()
        if not self.user32.GetClientRect(handle, ctypes.byref(client)):
            raise ctypes.WinError(ctypes.get_last_error())
        origin = wintypes.POINT(0, 0)
        if not self.user32.ClientToScreen(handle, ctypes.byref(origin)):
            raise ctypes.WinError(ctypes.get_last_error())
        return origin.x, origin.y, client.right - client.left, client.bottom - client.top

    def grab(self, hwnd: int, bounds: tuple[int, int, int, int]) -> bytes:
        from PIL import Image

        _, _, width, height = bounds
        g = self.gdi32
        dc = g.CreateCompatibleDC(None)
        if not dc:
            raise ctypes.WinError(ctypes.get_last_error())
        bitmap = old = None
        try:
            header = BitmapHeader(ctypes.sizeof(BitmapHeader), width, -height, 1, 32)
            pixels = ctypes.c_void_p()
            bitmap = g.CreateDIBSection(dc, ctypes.byref(header), 0, ctypes.byref(pixels), None, 0)
            if not bitmap or not pixels.value:
                raise ctypes.WinError(ctypes.get_last_error())
            old = g.SelectObject(dc, bitmap)
            if not old or old == wintypes.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            ctypes.memset(pixels, 0, width * height * 4)
            if not self.user32.PrintWindow(hwnd, dc, PW_CLIENTONLY_RENDERFULLCONTENT):
                raise OSError("PrintWindow could not capture the game client")
            data = ctypes.string_at(pixels, width * height * 4)
        finally:
            if old and old != wintypes.HANDLE(-1).value:
                g.SelectObject(dc, old)
            if bitmap:
                g.DeleteObject(bitmap)
            g.DeleteDC(dc)
        image = Image.frombytes("RGB", (width, height), data, "raw", "BGRX")
        if image.getbbox() is None:
            raise OSError("PrintWindow returned a blank game client")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def send_key(self, code: int, pressed: bool):
        if not 1 <= code <= 254:
            raise InputError(f"invalid virtual key: {code}")
        flags = 0 if pressed else KEYEVENTF_KEYUP
        scan = self.user32.MapVirtualKeyW(code, 0)
        self._send(WinInput(1, InputPayload(keyboard=KeyboardInput(code, scan, flags, 0, 0))))

    def send_mouse_button(self, button: str, pressed: bool):
        down, up = MOUSE_BUTTONS[button]
        self._send(WinInput(0, InputPayload(mouse=MouseInput(0, 0, 0, down if pressed else up))))

    def send_mouse_move(self, dx: int, dy: int):
        self._send(WinInput(0, InputPayload(mouse=MouseInput(dx, dy, 0, MOUSEEVENTF_MOVE))))

    def _send(self, event):
        if self.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
            raise InputError(f"SendInput delivered no event (Win32 error {ctypes.get_last_error()})")

    def post_wm_close(self, hwnd: int):
        if not self.user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())

    def terminate_process(self, process):
        process.terminate()
