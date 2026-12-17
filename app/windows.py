"""Windows process and window helpers. No process-name spoofing or concealment."""
from __future__ import annotations
import ctypes, os
import psutil

if os.name == "nt":
    user32 = ctypes.windll.user32
    EnumWindows = user32.EnumWindows
    GetWindowThreadProcessId = user32.GetWindowThreadProcessId
    IsWindowVisible = user32.IsWindowVisible
    ShowWindow = user32.ShowWindow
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
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd, _):
        owner = ctypes.c_ulong()
        GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            ShowWindow(hwnd, SW_SHOW if visible else SW_HIDE)
        return True
    EnumWindows(callback, 0)
