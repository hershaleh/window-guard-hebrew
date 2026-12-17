"""Windows process and window helpers. No process-name spoofing or concealment."""
from __future__ import annotations
import ctypes, ctypes.wintypes, os
import psutil

if os.name == "nt":
    user32 = ctypes.windll.user32
    _ENUM_PROC = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)
    EnumWindows = user32.EnumWindows
    EnumWindows.argtypes = [_ENUM_PROC, ctypes.c_void_p]
    EnumWindows.restype = ctypes.wintypes.BOOL
    GetWindowThreadProcessId = user32.GetWindowThreadProcessId
    GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    GetWindowThreadProcessId.restype = ctypes.c_ulong
    IsWindowVisible = user32.IsWindowVisible
    IsWindowVisible.argtypes = [ctypes.c_void_p]
    IsWindowVisible.restype = ctypes.wintypes.BOOL
    ShowWindow = user32.ShowWindow
    ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    ShowWindow.restype = ctypes.wintypes.BOOL
    SW_HIDE, SW_SHOW = 0, 5
else:
    user32 = None

def running_processes() -> list[tuple[int, str]]:
    found = []
    for proc in psutil.process_iter(["pid", "exe"]):
        try:
            path = proc.info.get("exe")
            if path: found.append((proc.info["pid"], os.path.normcase(os.path.abspath(path))))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found

def set_process_windows(pid: int, visible: bool) -> None:
    if user32 is None: return
    @_ENUM_PROC
    def callback(hwnd, _):
        owner = ctypes.c_ulong()
        GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            ShowWindow(hwnd, SW_SHOW if visible else SW_HIDE)
        return True
    EnumWindows(callback, 0)
