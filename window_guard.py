"""Window Guard: נעילת חלונות של יישומים נבחרים באמצעות קוד סודי."""
from __future__ import annotations

import base64, ctypes, hashlib, hmac, json, os, queue, secrets, subprocess, sys, threading, time, uuid, winreg, webbrowser, unicodedata
from ctypes import wintypes
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from runtime_state import read_status, read_unlocked, write_unlocked, read_prompt_requests, clear_prompt_requests

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    pystray = None
    Image = ImageDraw = None

APP_NAME = "חוסם התוכנות"
APP_VERSION = "0.6.1"
CONFIG_VERSION = 5
PBKDF2_ITERATIONS = 310_000
MONITOR_MS = 350
FAILED_LIMIT = 3
COOLDOWN_SECONDS = 15
SW_HIDE, SW_SHOW = 0, 5
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "WindowGuard"

GITHUB_REPO_URL = "https://github.com/hershaleh/window-guard-hebrew"
GITHUB_RELEASES_URL = GITHUB_REPO_URL + "/releases"
GITHUB_LATEST_RELEASE_URL = GITHUB_REPO_URL + "/releases/latest"
GITHUB_ISSUES_URL = GITHUB_REPO_URL + "/issues"
GITHUB_NEW_ISSUE_URL = GITHUB_REPO_URL + "/issues/new/choose"

if os.name != "nt":
    raise SystemExit("חוסם התוכנות פועל רק במערכת Windows.")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
    ]

user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL

# A dedicated thread owns the Win32 hotkey message queue.
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
HOTKEY_ID = 0x4A32

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class LockHotkey:
    """Registers Ctrl+Shift+L globally without additional packages."""

    def __init__(self, event_queue):
        self.event_queue = event_queue
        self.thread = None
        self.thread_id = None
        self.stop_event = threading.Event()

    def start(self):
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._worker, name="WindowGuardHotkey", daemon=True)
        self.thread.start()

    def _worker(self):
        self.thread_id = int(kernel32.GetCurrentThreadId())
        registered = bool(user32.RegisterHotKey(
            None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, ord("L")
        ))
        if not registered:
            self.event_queue.put(("hotkey-error", ctypes.get_last_error()))
            self.thread_id = None
            return
        self.event_queue.put(("hotkey-ready", None))
        try:
            msg = wintypes.MSG()
            while not self.stop_event.is_set():
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self.event_queue.put(("lock-all", None))
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.thread_id = None

    def stop(self):
        self.stop_event.set()
        thread_id = self.thread_id
        if thread_id:
            user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
        if self.thread is not None:
            self.thread.join(timeout=0.8)
        self.thread = None

APPDATA = Path(os.environ.get("APPDATA", str(Path.home()))) / "WindowGuard"
CONFIG_FILE = APPDATA / "config.json"
GUARDIAN_STOP_EVENT = "Local\\ChosemHaTochnayotGuardianStop"
GUARDIAN_DORMANT_EVENT = "Local\\ChosemHaTochnayotGuardianDormant"
GUARDIAN_SHOW_EVENT = "Local\\ChosemHaTochnayotGuardianShow"


def signal_guardian_stop() -> None:
    """Tell the separate guardian that the user intentionally exited the app."""
    try:
        open_event = kernel32.OpenEventW
        open_event.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        open_event.restype = wintypes.HANDLE
        handle = open_event(0x0002, False, GUARDIAN_STOP_EVENT)
        if handle:
            set_event = kernel32.SetEvent
            set_event.argtypes = [wintypes.HANDLE]
            set_event.restype = wintypes.BOOL
            set_event(handle)
            kernel32.CloseHandle(handle)
    except (AttributeError, OSError):
        pass

def request_guardian_show() -> bool:
    """Ask an already-running background Guardian to reopen the manager."""
    try:
        open_event = kernel32.OpenEventW
        open_event.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        open_event.restype = wintypes.HANDLE
        handle = open_event(0x0002, False, GUARDIAN_SHOW_EVENT)
        if not handle: return False
        set_event = kernel32.SetEvent
        set_event.argtypes = [wintypes.HANDLE]
        set_event.restype = wintypes.BOOL
        result = bool(set_event(handle))
        kernel32.CloseHandle(handle)
        return result
    except (AttributeError, OSError):
        return False
def signal_guardian_dormant() -> None:
    """Tell Guardian the visible UI closed while protection remains active."""
    try:
        open_event = kernel32.OpenEventW
        open_event.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        open_event.restype = wintypes.HANDLE
        handle = open_event(0x0002, False, GUARDIAN_DORMANT_EVENT)
        if handle:
            set_event = kernel32.SetEvent
            set_event.argtypes = [wintypes.HANDLE]
            set_event.restype = wintypes.BOOL
            set_event(handle)
            kernel32.CloseHandle(handle)
    except (AttributeError, OSError):
        pass
def norm(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))

def process_path(pid: int) -> str | None:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else None
    finally:
        kernel32.CloseHandle(h)

def own_path() -> str:
    return norm(sys.executable if getattr(sys, "frozen", False) else Path(__file__).resolve())

def window_title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value

def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)

def processes() -> dict[int, dict]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    result = {}
    try:
        e = PROCESSENTRY32W(); e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(e)):
            return result
        while True:
            result[int(e.th32ProcessID)] = {"name": e.szExeFile, "parent": int(e.th32ParentProcessID)}
            e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if not kernel32.Process32NextW(snap, ctypes.byref(e)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return result

def descendants(procs: dict[int, dict], roots: set[int]) -> set[int]:
    out = set(roots)
    changed = True
    while changed:
        changed = False
        for pid, info in procs.items():
            if pid not in out and info.get("parent") in out:
                out.add(pid); changed = True
    return out

def target_pids(app: dict, procs: dict[int, dict] | None = None) -> set[int]:
    procs = procs or processes()
    wanted_name = str(app.get("name", "")).casefold()
    wanted_path = str(app.get("path", "")).strip()
    same_name, exact = set(), set()
    for pid, info in procs.items():
        if pid == os.getpid() or str(info.get("name", "")).casefold() != wanted_name:
            continue
        same_name.add(pid)
        if wanted_path:
            p = process_path(pid)
            if p:
                try:
                    if norm(p) == norm(wanted_path):
                        exact.add(pid)
                except (OSError, ValueError):
                    pass
    roots = exact or same_name
    return descendants(procs, roots) if roots else set()

def app_windows(app: dict, visible_only=True, procs=None) -> list[int]:
    procs = procs or processes()
    pids = target_pids(app, procs)
    if not pids:
        return []
    found = []
    @WNDENUMPROC
    def cb(hwnd, _):
        if not user32.IsWindow(hwnd): return True
        if visible_only and not user32.IsWindowVisible(hwnd): return True
        if window_pid(hwnd) in pids: found.append(int(hwnd))
        return True
    user32.EnumWindows(cb, 0)
    return found

def visible_apps() -> list[dict]:
    procs = processes(); own = os.getpid(); out = []
    @WNDENUMPROC
    def cb(hwnd, _):
        if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd): return True
        title = window_title(hwnd).strip()
        if not title: return True
        pid = window_pid(hwnd)
        if not pid or pid == own: return True
        info = procs.get(pid, {})
        out.append({"pid": pid, "title": title, "name": str(info.get("name", "?")), "path": process_path(pid) or ""})
        return True
    user32.EnumWindows(cb, 0)
    return sorted(out, key=lambda x: (x["title"].casefold(), x["name"].casefold(), x["pid"]))

def hide(hwnd: int) -> bool:
    if not user32.IsWindow(hwnd): return False
    user32.ShowWindow(hwnd, SW_HIDE); return True

def show(hwnd: int) -> bool:
    if not user32.IsWindow(hwnd): return False
    user32.ShowWindow(hwnd, SW_SHOW); return True

def app_id(name: str, path: str) -> str:
    return hashlib.sha256(f"{name.casefold()}|{path.casefold()}".encode()).hexdigest()[:16]

DEFAULT_SETTINGS = {
    "close_to_tray": True,
    "start_hidden_at_startup": True,
    "confirm_remove": True,
    "enable_global_hotkey": False,
    "monitor_ms": 350,
}


def clean_settings(value):
    data = value if isinstance(value, dict) else {}
    settings = DEFAULT_SETTINGS.copy()
    for key in ("close_to_tray", "start_hidden_at_startup", "confirm_remove", "enable_global_hotkey"):
        if key in data:
            settings[key] = bool(data[key])
    try:
        ms = int(data.get("monitor_ms", 350))
    except (TypeError, ValueError):
        ms = 350
    settings["monitor_ms"] = ms if ms in (250, 350, 500, 1000) else 350
    return settings


def default_config():
    return {
        "config_version": CONFIG_VERSION,
        "pin": None,
        "protected_apps": [],
        "start_with_windows": False,
        "settings": DEFAULT_SETTINGS.copy(),
    }

def save_config(cfg):
    APPDATA.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_FILE)

def load_config():
    cfg = default_config()
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict): cfg.update(data)
        except (OSError, json.JSONDecodeError):
            pass
    apps = cfg.get("protected_apps") if isinstance(cfg.get("protected_apps"), list) else []
    old = str(cfg.get("target_path", "")).strip()
    if old and not apps: apps = [{"name": Path(old).name, "path": old}]
    migrated = []
    for a in apps:
        if not isinstance(a, dict): continue
        name, path = str(a.get("name", "")).strip(), str(a.get("path", "")).strip()
        if not name and path: name = Path(path).name
        if not name: continue
        migrated.append({"id": str(a.get("id") or app_id(name, path)), "name": name, "path": path, "relock_on_close": True})
    cfg = {
        "config_version": CONFIG_VERSION,
        "pin": cfg.get("pin"),
        "protected_apps": migrated,
        "start_with_windows": bool(cfg.get("start_with_windows", False)),
        "settings": clean_settings(cfg.get("settings")),
    }
    save_config(cfg)
    return cfg

def normalize_pin(pin: str) -> str:
    """Normalize visually equivalent Unicode input and ignore accidental edge spaces."""
    return unicodedata.normalize("NFC", str(pin)).strip()

def make_pin(pin: str) -> dict:
    pin = normalize_pin(pin)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return {"algorithm": "pbkdf2_hmac_sha256", "iterations": PBKDF2_ITERATIONS, "salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(digest).decode()}

def check_pin(pin: str, rec: dict | None) -> bool:
    if not isinstance(rec, dict): return False
    try:
        salt = base64.b64decode(rec["salt"], validate=True)
        expected = base64.b64decode(rec["hash"], validate=True)
        actual = hashlib.pbkdf2_hmac("sha256", normalize_pin(pin).encode("utf-8"), salt, int(rec["iterations"]))
        return hmac.compare_digest(actual, expected)
    except (KeyError, TypeError, ValueError):
        return False

def startup_cmd():
    if getattr(sys, "frozen", False): return f'"{sys.executable}" --startup'
    exe = Path(sys.executable); pyw = exe.with_name("pythonw.exe"); runner = pyw if pyw.exists() else exe
    return f'"{runner}" "{Path(__file__).resolve()}" --startup'

def set_startup(enabled: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled: winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, startup_cmd())
        else:
            try: winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError: pass

def startup_exists() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE) as key:
            winreg.QueryValueEx(key, RUN_VALUE); return True
    except OSError: return False

def resource_path(filename: str) -> Path:
    """Resolve files in the source tree or in PyInstaller's temporary bundle."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / filename


# Windows uses different icon sizes for the title bar and taskbar. Keep the
# original artwork but supply native-size Win32 icons instead of letting Tk
# scale the first PNG it happens to select.
_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010
_WM_SETICON = 0x0080
_ICON_SMALL = 0
_ICON_BIG = 1
_GA_ROOT = 2
_wg_native_icons = {}


def _install_native_icon(window) -> None:
    if not window.winfo_exists():
        return
    icon_path = resource_path("assets/window_guard.ico")
    if not icon_path.is_file():
        return
    try:
        load_image = user32.LoadImageW
        load_image.argtypes = (wintypes.HINSTANCE, wintypes.LPCWSTR,
                               wintypes.UINT, ctypes.c_int, ctypes.c_int,
                               wintypes.UINT)
        load_image.restype = ctypes.c_void_p
        get_ancestor = user32.GetAncestor
        get_ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
        get_ancestor.restype = wintypes.HWND
        send_message = user32.SendMessageW
        send_message.argtypes = (wintypes.HWND, wintypes.UINT,
                                 ctypes.c_size_t, ctypes.c_ssize_t)
        send_message.restype = ctypes.c_ssize_t
        hwnd = get_ancestor(wintypes.HWND(window.winfo_id()), _GA_ROOT)
        if not hwnd:
            return
        try:
            get_dpi = user32.GetDpiForWindow
            get_dpi.argtypes = (wintypes.HWND,)
            get_dpi.restype = wintypes.UINT
            dpi = get_dpi(hwnd) or 96
        except AttributeError:
            dpi = 96

        for kind, base_size in ((_ICON_SMALL, 16), (_ICON_BIG, 32)):
            pixels = max(16, round(base_size * dpi / 96))
            # Reuse the handles: top-level dialogs share the same icon assets.
            if pixels not in _wg_native_icons:
                handle = load_image(None, str(icon_path), _IMAGE_ICON,
                                    pixels, pixels, _LR_LOADFROMFILE)
                if not handle:
                    continue
                _wg_native_icons[pixels] = handle
            send_message(hwnd, _WM_SETICON, kind, _wg_native_icons[pixels])
    except (OSError, AttributeError, ValueError):
        # Tk's iconbitmap below is the fallback if these Windows APIs fail.
        return


def apply_window_icon(window) -> None:
    icon_path = resource_path("assets/window_guard.ico")
    if icon_path.is_file():
        try:
            window.iconbitmap(str(icon_path))
        except tk.TclError:
            pass
        # The wrapper HWND is ready after the Tk window has been mapped.
        window.after_idle(lambda w=window: _install_native_icon(w))


def new_window(parent):
    win = tk.Toplevel(parent)
    apply_window_icon(win)
    return win


def tray_image():
    """Load the PNG used by the tray icon."""
    # Use the same original-art icon set as the taskbar, rather than resizing a 1024px image.
    icon_path = resource_path("assets/tray_icon_32.png")
    return Image.open(icon_path).convert("RGBA")


def program_dir() -> Path:
    """Folder containing ChosemHaTochnayot.exe or window_guard.py."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

def open_local_document(filename: str, parent=None) -> None:
    path = program_dir() / filename
    if not path.exists():
        messagebox.showerror(
            APP_NAME,
            f"קובץ העזרה לא נמצא:\n\n{path}\n\nיש לשמור את קובצי העזרה באותה תיקייה שבה נמצא ChosemHaTochnayot.exe.",
            parent=parent,
        )
        return
    try:
        if path.suffix.lower() == ".html":
            webbrowser.open(path.as_uri())
        else:
            os.startfile(str(path))
    except Exception as exc:
        messagebox.showerror(APP_NAME, f"לא ניתן לפתוח את קובץ העזרה.\n\n{exc}", parent=parent)

def open_web_url(url: str, parent=None, label: str = "web page") -> None:
    try:
        opened = webbrowser.open_new_tab(url)
        if opened is False:
            raise RuntimeError("The default browser did not accept the request.")
    except Exception as exc:
        messagebox.showerror(APP_NAME, f"לא ניתן לפתוח את {label}.\n\n{exc}", parent=parent)

class WindowGuard:
    def __init__(self, root: tk.Tk, start_hidden=False):
        self.root = root
        self.cfg = load_config()
        self.unlocked: set[str] = read_unlocked()
        self.dismissed: set[str] = set()
        self.last_pids: dict[str, set[int]] = {}
        self.hidden: dict[str, set[int]] = read_status()
        self.last_status_windows: dict[str, set[int]] = {}
        self.external_enforcement = bool(getattr(sys, "frozen", False) and "--supervised" in sys.argv)
        self.background_prompt_only = "--protected-prompt" in sys.argv
        self.queue: list[str] = []
        self.current: str | None = None
        self.lock_win = self.pin_entry = self.unlock_btn = None
        self.failed = 0
        self.cooldown_until = 0.0
        self.tray = None
        self._closing = False
        self._settings_win = None
        self._last_refresh = 0.0
        self.status = tk.StringVar(value="ההגנה פעילה.")
        self.lock_text = tk.StringVar(value="יש להזין קוד סודי.")
        self.startup_var = tk.BooleanVar(value=startup_exists())
        self.events = queue.Queue()
        self.hotkey = LockHotkey(self.events)

        if self.background_prompt_only:
            self.root.withdraw()
            self.root.after(150, self.monitor)
            return

        if not self.authenticate_startup():
            self._closing = True
            signal_guardian_dormant()
            self.root.destroy()
            return

        # The manager PIN also authorizes protected apps that were already running.
        running_ids = {str(app["id"]) for app in self.apps() if target_pids(app)}
        if running_ids:
            self.unlocked.update(running_ids)
            write_unlocked(self.unlocked)

        self.build_ui()
        self.refresh()
        self.root.protocol("WM_DELETE_WINDOW", self.on_main_close)
        self.start_tray()
        self.update_global_hotkey()

        if start_hidden and self.settings().get("start_hidden_at_startup", True):
            self.root.after(100, self.root.withdraw)
        self.root.after(200, self.poll_events)
        self.root.after(250, self.monitor)

    def settings(self):
        return self.cfg.get("settings", DEFAULT_SETTINGS)

    def update_global_hotkey(self):
        self.hotkey.stop()
        if self.settings().get("enable_global_hotkey", False):
            self.hotkey.start()

    def poll_events(self):
        if self._closing:
            return
        try:
            while True:
                action, data = self.events.get_nowait()
                if action == "lock-all":
                    self.lock_all()
                elif action == "hotkey-ready":
                    self.status.set("קיצור המקשים Ctrl+Shift+L הופעל.")
                elif action == "hotkey-error":
                    self.status.set("לא ניתן להפעיל את Ctrl+Shift+L; ייתכן שתוכנה אחרת משתמשת בקיצור הזה.")
        except queue.Empty:
            pass
        self.root.after(200, self.poll_events)

    def on_main_close(self):
        if self.settings().get("close_to_tray", True):
            self.hide_to_tray()
        else:
            self.exit_app()

    def apps(self): return self.cfg.get("protected_apps", [])
    def by_id(self, aid): return next((a for a in self.apps() if a.get("id") == aid), None)

    def authenticate_startup(self):
        """Require authentication before exposing any management controls."""
        self.root.deiconify()
        existing_pin = self.cfg.get("pin")
        win = new_window(self.root)
        win.title("כניסה לחוסם התוכנות")
        win.geometry("440x300" if existing_pin else "460x370")
        win.resizable(False, False)
        win.transient(self.root)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", win.destroy)

        frame = ttk.Frame(win, padding=24)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=APP_NAME, font=("Segoe UI", 19, "bold")).pack(pady=(0, 8))
        if existing_pin:
            ttk.Label(frame, text="יש להזין קוד סודי כדי להיכנס לתוכנה.", justify="center").pack(pady=(0, 14))
        else:
            ttk.Label(
                frame,
                text="עדיין לא הוגדר קוד סודי. כדי להגן על רשימת התוכנות וההגדרות, יש ליצור קוד לפני הכניסה.",
                wraplength=400, justify="center",
            ).pack(pady=(0, 14))

        ttk.Label(frame, text="קוד סודי:", anchor="e").pack(fill="x")
        pin_entry = ttk.Entry(frame, show="*", justify="left", exportselection=False, font=("Segoe UI", 13))
        pin_entry.pack(fill="x", pady=(4, 10))
        confirm_entry = None
        if not existing_pin:
            ttk.Label(frame, text="אימות הקוד:", anchor="e").pack(fill="x")
            confirm_entry = ttk.Entry(frame, show="*", justify="left", exportselection=False, font=("Segoe UI", 13))
            confirm_entry.pack(fill="x", pady=(4, 8))

        visible = tk.BooleanVar(value=False)
        def toggle_visibility():
            mask = "" if visible.get() else "*"
            pin_entry.configure(show=mask)
            if confirm_entry is not None:
                confirm_entry.configure(show=mask)
        ttk.Checkbutton(frame, text="הצגת הקוד", variable=visible, command=toggle_visibility).pack(anchor="e")

        message = tk.StringVar(value="")
        ttk.Label(frame, textvariable=message, foreground="#b00020", wraplength=400, justify="center").pack(pady=(8, 4))
        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        accepted = {"value": False}
        attempts = {"count": 0}
        cooldown = {"until": 0.0}

        def submit(event=None):
            if existing_pin:
                remain = int(cooldown["until"] - time.time())
                if remain > 0:
                    message.set(f"ניסיונות רבים מדי. אפשר לנסות שוב בעוד {remain + 1} שניות.")
                    return
                entered = normalize_pin(pin_entry.get())
                pin_entry.delete(0, "end")
                if check_pin(entered, existing_pin):
                    accepted["value"] = True
                    win.destroy()
                    return
                attempts["count"] += 1
                if attempts["count"] >= FAILED_LIMIT:
                    attempts["count"] = 0
                    cooldown["until"] = time.time() + COOLDOWN_SECONDS
                    pin_entry.configure(state="disabled")
                    login_btn.configure(state="disabled")
                    def tick():
                        remain = int(cooldown["until"] - time.time())
                        if remain <= 0:
                            pin_entry.configure(state="normal")
                            login_btn.configure(state="normal")
                            message.set("אפשר לנסות שוב.")
                            pin_entry.focus_force()
                        else:
                            message.set(f"ניסיונות רבים מדי. אפשר לנסות שוב בעוד {remain + 1} שניות.")
                            win.after(250, tick)
                    tick()
                else:
                    message.set(f"קוד שגוי. נותרו {FAILED_LIMIT - attempts['count']} ניסיונות לפני השהיה.")
                    pin_entry.focus_force()
            else:
                pin = normalize_pin(pin_entry.get())
                again = normalize_pin(confirm_entry.get())
                if not 4 <= len(pin) <= 64 or any(ord(ch) < 32 for ch in pin):
                    message.set("הקוד חייב להכיל 4 עד 64 תווים, ללא תווי בקרה.")
                    pin_entry.focus_force()
                    return
                if pin != again:
                    message.set("הקודים אינם תואמים. בדוק את שני השדות.")
                    confirm_entry.focus_force()
                    return
                self.cfg["pin"] = make_pin(pin)
                save_config(self.cfg)
                accepted["value"] = True
                win.destroy()

        login_btn = ttk.Button(buttons, text="כניסה" if existing_pin else "שמירת הקוד וכניסה", command=submit)
        login_btn.pack(side="right", padx=4)
        ttk.Button(buttons, text="יציאה", command=win.destroy).pack(side="right", padx=4)
        pin_entry.bind("<Return>", lambda event: confirm_entry.focus_set() if confirm_entry is not None else submit())
        if confirm_entry is not None:
            confirm_entry.bind("<Return>", submit)
        win.grab_set()
        pin_entry.focus_force()
        self.root.wait_window(win)
        if accepted["value"]:
            self.root.deiconify()
        return accepted["value"]

    def build_ui(self):
        self.root.title(f"{APP_NAME} {APP_VERSION}"); self.root.geometry("900x560"); self.root.minsize(800,500)
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="נעילת הכול כעת", command=self.lock_all)
        file_menu.add_command(label="מזעור לאזור ההודעות", command=self.hide_to_tray)
        file_menu.add_separator()
        file_menu.add_command(label="יציאה", command=self.exit_app)
        menubar.add_cascade(label="קובץ", menu=file_menu)

        apps_menu = tk.Menu(menubar, tearoff=0)
        apps_menu.add_command(label="הוספת תוכנה פעילה...", command=self.add_running)
        apps_menu.add_command(label="בחירת קובץ EXE...", command=self.browse)
        apps_menu.add_separator()
        apps_menu.add_command(label="נעילת התוכנה שנבחרה", command=self.lock_selected)
        apps_menu.add_command(label="הסרת התוכנה שנבחרה", command=self.remove)
        menubar.add_cascade(label="תוכנות", menu=apps_menu)

        tools_menu = tk.Menu(menubar, tearoff=0)
        tools_menu.add_command(label="הגדרת קוד סודי / שינוי קוד", command=self.set_pin)
        tools_menu.add_command(label="אבחון", command=self.diagnostics)
        tools_menu.add_command(label="ייצוא דוח אבחון...", command=self.export_diagnostics)
        tools_menu.add_command(label="הגדרות...", command=self.open_settings)
        tools_menu.add_separator()
        tools_menu.add_command(label="פתיחת תיקיית ההגדרות", command=self.open_config_folder)
        tools_menu.add_command(label="פתיחת תיקיית התוכנה", command=self.open_program_folder)
        tools_menu.add_separator()
        tools_menu.add_command(label="הסרת חוסם התוכנות...", command=self.uninstall_app)
        tools_menu.add_separator()
        tools_menu.add_checkbutton(
            label="הפעלת חוסם התוכנות עם Windows",
            variable=self.startup_var,
            command=self.toggle_startup,
        )
        menubar.add_cascade(label="כלים", menu=tools_menu)

        github_menu = tk.Menu(menubar, tearoff=0)
        github_menu.add_command(label="פתיחת המאגר ב־GitHub", command=self.open_github_repository)
        github_menu.add_command(label="הגרסה האחרונה", command=self.open_github_latest_release)
        github_menu.add_command(label="בדיקת עדכונים (GitHub)", command=self.check_for_updates)
        github_menu.add_command(label="כל הגרסאות", command=self.open_github_releases)
        github_menu.add_separator()
        github_menu.add_command(label="דיווח על תקלה / הצעת תכונה", command=self.open_github_new_issue)
        github_menu.add_command(label="צפייה בתקלות פתוחות", command=self.open_github_issues)
        github_menu.add_separator()
        github_menu.add_command(label="העתקת כתובת המאגר", command=self.copy_github_url)
        menubar.add_cascade(label="GitHub", menu=github_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="מדריך עזרה (HTML)", command=self.open_help_html)
        help_menu.add_command(label="מדריך למשתמש בעברית (PDF)", command=self.open_help_pdf)
        help_menu.add_separator()
        help_menu.add_command(label="אודות חוסם התוכנות", command=self.about)
        menubar.add_cascade(label="עזרה", menu=help_menu)
        self.root.config(menu=menubar)
        main = ttk.Frame(self.root, padding=16); main.pack(fill="both", expand=True); main.columnconfigure(0,weight=1); main.rowconfigure(3,weight=1)
        ttk.Label(main,text=APP_NAME,font=("Segoe UI",20,"bold"),anchor="e").grid(row=0,column=0,sticky="e")
        ttk.Label(main,text="התוכנות נשארות ברשימת ההגנה. פתיחה בקוד תקפה עד לסגירה מלאה של התוכנה.",wraplength=840,justify="right").grid(row=1,column=0,sticky="e",pady=(2,14))
        bar=ttk.Frame(main); bar.grid(row=2,column=0,sticky="ew",pady=(0,8))
        ttk.Button(bar,text="הוספת תוכנה פעילה",command=self.add_running).pack(side="right")
        ttk.Button(bar,text="בחירת קובץ EXE...",command=self.browse).pack(side="right",padx=(8,0))
        ttk.Button(bar,text="הסרת התוכנה שנבחרה",command=self.remove).pack(side="right",padx=(8,0))
        ttk.Button(bar,text="הגדרות",command=self.open_settings).pack(side="right")
        ttk.Button(bar,text="אבחון",command=self.diagnostics).pack(side="right",padx=(0,8))
        box=ttk.LabelFrame(main,text="תוכנות מוגנות",padding=8); box.grid(row=3,column=0,sticky="nsew"); box.columnconfigure(0,weight=1); box.rowconfigure(0,weight=1)
        self.tree=ttk.Treeview(box,columns=("name","state","running","path"),show="headings",selectmode="browse"); self.tree.grid(row=0,column=0,sticky="nsew")
        for col,title,width in (("name","קובץ הפעלה",150),("state","מצב הגנה",110),("running","פעילה",90),("path","נתיב לקובץ",500)):
            self.tree.heading(col,text=title); self.tree.column(col,width=width,anchor="center" if col in ("state","running") else "w")
        sc=ttk.Scrollbar(box,orient="vertical",command=self.tree.yview); sc.grid(row=0,column=1,sticky="ns"); self.tree.configure(yscrollcommand=sc.set)
        acts=ttk.Frame(main); acts.grid(row=4,column=0,sticky="ew",pady=(14,8))
        ttk.Button(acts,text="הגדרת קוד סודי / שינוי קוד",command=self.set_pin).pack(side="right")
        ttk.Button(acts,text="נעילת התוכנה שנבחרה",command=self.lock_selected).pack(side="right")
        ttk.Button(acts,text="נעילת הכול כעת",command=self.lock_all).pack(side="right",padx=(0,8))
        ttk.Checkbutton(main,text="הפעלת חוסם התוכנות עם Windows",variable=self.startup_var,command=self.toggle_startup).grid(row=5,column=0,sticky="e",pady=(2,8))
        ttk.Separator(main).grid(row=6,column=0,sticky="ew",pady=(4,10)); ttk.Label(main,textvariable=self.status,wraplength=840,anchor="e",justify="right").grid(row=7,column=0,sticky="e")
        ttk.Label(main,text="לאחר סגירה מלאה של תוכנה שנפתחה, היא ננעלת אוטומטית לקראת ההפעלה הבאה.",wraplength=840,justify="right").grid(row=8,column=0,sticky="e",pady=(8,0))

    def refresh(self):
        selected=self.tree.selection(); idx=None
        if selected:
            try: idx=int(selected[0].split("_",1)[1])
            except: pass
        for x in self.tree.get_children(): self.tree.delete(x)
        procs=processes()
        for i,a in enumerate(self.apps()):
            aid=str(a["id"]); running="כן" if target_pids(a,procs) else "לא"; state="פתוחה" if aid in self.unlocked else "נעולה"
            self.tree.insert("","end",iid=f"app_{i}",values=(a["name"],state,running,a["path"]))
        if idx is not None and self.tree.exists(f"app_{idx}"): self.tree.selection_set(f"app_{idx}")

    def selected_app(self):
        s=self.tree.selection()
        if not s: return None
        try: i=int(s[0].split("_",1)[1]); return self.apps()[i]
        except: return None

    def duplicate(self,name,path):
        for a in self.apps():
            try:
                if path and a.get("path") and norm(path)==norm(a["path"]): return True
            except: pass
        return False

    def add_app(self,name,path):
        if self.duplicate(name,path): messagebox.showinfo(APP_NAME,"התוכנה הזאת כבר מוגנת.",parent=self.root); return
        self.apps().append({"id":uuid.uuid4().hex[:16],"name":name,"path":path,"relock_on_close":True}); save_config(self.cfg); self.status.set(f"התוכנה {name} נוספה. כברירת מחדל היא נעולה."); self.refresh()

    def add_running(self):
        win=new_window(self.root); win.title("בחירת תוכנה פעילה"); win.geometry("1000x570"); win.transient(self.root)
        f=ttk.Frame(win,padding=12); f.pack(fill="both",expand=True); f.rowconfigure(2,weight=1); f.columnconfigure(0,weight=1)
        ttk.Label(f,text="בחירת תוכנה פעילה",font=("Segoe UI",16,"bold")).grid(row=0,column=0,sticky="e")
        ttk.Label(f,text="בחר את קובץ ההפעלה של התוכנה הפתוחה. חוסם התוכנות יזכור אותה גם לאחר סגירתה.",justify="right").grid(row=1,column=0,sticky="e",pady=(4,10))
        tree=ttk.Treeview(f,columns=("title","exe","pid","path"),show="headings"); tree.grid(row=2,column=0,sticky="nsew")
        for c,t,w in (("title","כותרת החלון",320),("exe","קובץ הפעלה",140),("pid","מזהה תהליך",80),("path","נתיב לקובץ",420)):
            tree.heading(c,text=t); tree.column(c,width=w)
        items={}; status=tk.StringVar(); bottom=ttk.Frame(f); bottom.grid(row=3,column=0,sticky="ew",pady=(10,0)); ttk.Label(bottom,textvariable=status).pack(side="right")
        def refill():
            for x in tree.get_children(): tree.delete(x)
            items.clear(); data=visible_apps()
            for i,a in enumerate(data):
                iid=f"run_{i}"; items[iid]=a; tree.insert("","end",iid=iid,values=(a["title"],a["name"],a["pid"],a["path"] or "(הנתיב אינו זמין)"))
            status.set(f"נמצאו {len(data)} חלונות גלויים.")
        def choose():
            s=tree.selection()
            if not s: return messagebox.showwarning(APP_NAME,"יש לבחור תוכנה תחילה.",parent=win)
            a=items.get(s[0]); path=a.get("path","") if a else ""
            if not a or not path: return messagebox.showerror(APP_NAME,"נתיב קובץ ההפעלה אינו זמין. נסה לבחור קובץ EXE או להפעיל את חוסם התוכנות כמנהל מערכת.",parent=win)
            try:
                if norm(path)==own_path(): return messagebox.showerror(APP_NAME,"חוסם התוכנות אינו יכול להגן על עצמו.",parent=win)
            except: pass
            self.add_app(a["name"],path); win.destroy()
        ttk.Button(bottom,text="רענון",command=refill).pack(side="right",padx=(8,0)); ttk.Button(bottom,text="הוספת התוכנה שנבחרה",command=choose).pack(side="right")
        tree.bind("<Double-1>",lambda e:choose()); refill()

    def browse(self):
        p=filedialog.askopenfilename(title="בחירת תוכנה",filetypes=[("תוכנות Windows","*.exe"),("כל הקבצים","*.*")])
        if not p: return
        try:
            if norm(p)==own_path(): return messagebox.showerror(APP_NAME,"חוסם התוכנות אינו יכול להגן על עצמו.",parent=self.root)
        except: pass
        self.add_app(Path(p).name,p)

    def remove(self):
        app = self.selected_app()
        if not app:
            messagebox.showwarning(APP_NAME, "יש לבחור תוכנה מוגנת תחילה.", parent=self.root)
            return
        if self.settings().get("confirm_remove", True):
            confirm = messagebox.askyesno(
                APP_NAME,
                f"להסיר את ההגנה מהתוכנה {app['name']}?\nלא יידרש עוד קוד סודי כדי לפתוח אותה.",
                parent=self.root,
            )
            if not confirm:
                return
        aid = str(app["id"])
        self.unlocked.discard(aid)
        for hwnd in self.hidden.pop(aid, set()):
            show(hwnd)
        self.queue = [item for item in self.queue if item != aid]
        self.cfg["protected_apps"] = [x for x in self.apps() if x.get("id") != aid]
        save_config(self.cfg)
        if self.current == aid:
            self.finish_prompt()
        self.status.set(f"ההגנה הוסרה מהתוכנה {app['name']}.")
        self.refresh()

    def set_pin(self):
        old = self.cfg.get("pin")
        if old:
            cur = simpledialog.askstring(
                APP_NAME, "יש להזין את הקוד הסודי הנוכחי:", show="*", parent=self.root
            )
            if cur is None:
                return
            if not check_pin(cur, old):
                messagebox.showerror(APP_NAME, "הקוד הסודי הנוכחי שגוי.", parent=self.root)
                return

        win = new_window(self.root)
        win.title("הגדרת קוד סודי חדש")
        win.geometry("470x330")
        win.resizable(False, False)
        win.transient(self.root)
        frame = ttk.Frame(win, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="הגדרת קוד סודי חדש", font=("Segoe UI", 15, "bold")).pack(pady=(0, 8))
        ttk.Label(
            frame,
            text="אפשר להשתמש במספרים, באותיות ובסימנים. אורך הקוד: 4 עד 64 תווים.",
            wraplength=420, justify="right",
        ).pack(pady=(0, 12))

        first = ttk.Frame(frame)
        first.pack(fill="x", pady=5)
        ttk.Label(first, text="קוד חדש:", width=14, anchor="e").pack(side="right")
        pin_entry = ttk.Entry(first, show="*", justify="left", exportselection=False)
        pin_entry.pack(side="right", fill="x", expand=True)

        second = ttk.Frame(frame)
        second.pack(fill="x", pady=5)
        ttk.Label(second, text="אימות הקוד:", width=14, anchor="e").pack(side="right")
        confirm_entry = ttk.Entry(second, show="*", justify="left", exportselection=False)
        confirm_entry.pack(side="right", fill="x", expand=True)

        visible = tk.BooleanVar(value=False)
        def toggle_visibility():
            mask = "" if visible.get() else "*"
            pin_entry.configure(show=mask)
            confirm_entry.configure(show=mask)
        ttk.Checkbutton(frame, text="הצגת הקוד", variable=visible, command=toggle_visibility).pack(anchor="e", pady=(5, 10))

        result = {"pin": None}
        def save_new_pin(event=None):
            pin = normalize_pin(pin_entry.get())
            again = normalize_pin(confirm_entry.get())
            if not 4 <= len(pin) <= 64 or any(ord(ch) < 32 for ch in pin):
                messagebox.showerror(APP_NAME, "הקוד חייב להכיל 4 עד 64 תווים, ללא תווי בקרה.", parent=win)
                pin_entry.focus_set()
                return
            if pin != again:
                messagebox.showerror(APP_NAME, "הקודים אינם תואמים. בדוק את שני השדות ונסה שוב.", parent=win)
                confirm_entry.focus_set()
                confirm_entry.selection_range(0, "end")
                return
            result["pin"] = pin
            win.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="שמירה", command=save_new_pin).pack(side="right", padx=4)
        ttk.Button(buttons, text="ביטול", command=win.destroy).pack(side="right", padx=4)
        pin_entry.bind("<Return>", lambda event: confirm_entry.focus_set())
        confirm_entry.bind("<Return>", save_new_pin)
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.grab_set()
        pin_entry.focus_force()
        self.root.wait_window(win)

        if result["pin"] is None:
            return
        self.cfg["pin"] = make_pin(result["pin"])
        save_config(self.cfg)
        self.status.set("הקוד הסודי נשמר.")
        messagebox.showinfo(APP_NAME, "הקוד הסודי נשמר בהצלחה.", parent=self.root)

    def lock_one(self, a, prompt=True):
        if not self.cfg.get("pin"):
            return messagebox.showerror(APP_NAME, "יש להגדיר קוד סודי תחילה.", parent=self.root)
        aid = str(a["id"])
        self.unlocked.discard(aid)
        write_unlocked(self.unlocked)
        if not self.external_enforcement:
            handles = self.hidden.setdefault(aid, set())
            for hwnd in app_windows(a, True):
                if hide(hwnd):
                    handles.add(hwnd)
        if prompt and target_pids(a):
            self.enqueue(aid)
        self.status.set(f"התוכנה {a['name']} נעולה.")
        self.refresh()

    def lock_selected(self):
        a=self.selected_app()
        if not a: return messagebox.showwarning(APP_NAME,"יש לבחור תוכנה מוגנת תחילה.",parent=self.root)
        self.lock_one(a)

    def lock_all(self):
        if not self.cfg.get("pin"):
            return messagebox.showerror(APP_NAME, "יש להגדיר קוד סודי תחילה.", parent=self.root)
        self.unlocked.clear()
        write_unlocked(self.unlocked)
        procs = processes()
        for app in self.apps():
            aid = str(app["id"])
            if not self.external_enforcement:
                handles = self.hidden.setdefault(aid, set())
                for hwnd in app_windows(app, True, procs):
                    if hide(hwnd):
                        handles.add(hwnd)
            if target_pids(app, procs):
                self.enqueue(aid, False)
        self.show_next()
        self.status.set("כל התוכנות המוגנות נעולות.")
        self.refresh()

    def enqueue(self,aid,show_now=True):
        if aid in self.unlocked or aid==self.current: return
        if aid not in self.queue: self.queue.append(aid)
        if show_now: self.show_next()

    def show_next(self):
        if self.current is not None: return
        while self.queue:
            aid=self.queue.pop(0); a=self.by_id(aid)
            if not a or aid in self.unlocked or aid in self.dismissed: continue
            if not target_pids(a) and not self.hidden.get(aid): continue
            self.current=aid; self.failed=0; self.cooldown_until=0; self.lock_text.set(f"התוכנה {a['name']} מוגנת. יש להזין קוד סודי כדי לפתוח אותה."); self.make_lock_window(a); return

    def make_lock_window(self,a):
        if self.lock_win and self.lock_win.winfo_exists(): self.lock_win.lift(); return
        w=new_window(self.root); self.lock_win=w; w.title(f"{APP_NAME} - {a['name']}"); w.geometry("480x290"); w.resizable(False,False); w.transient(self.root); w.attributes("-topmost",True); w.protocol("WM_DELETE_WINDOW",self.dismiss_lock_prompt)
        f=ttk.Frame(w,padding=24); f.pack(fill="both",expand=True); ttk.Label(f,text=APP_NAME,font=("Segoe UI",18,"bold")).pack(); ttk.Label(f,text=f"התוכנה {a['name']} נעולה.",font=("Segoe UI",11)).pack(pady=(8,12)); ttk.Label(f,textvariable=self.lock_text,wraplength=420,justify="center").pack()
        self.pin_entry=ttk.Entry(f,show="*",justify="center",font=("Segoe UI",14)); self.pin_entry.pack(fill="x",pady=12); self.pin_entry.bind("<Return>",lambda e:self.try_unlock()); self.unlock_btn=ttk.Button(f,text="פתיחה",command=self.try_unlock); self.unlock_btn.pack(); self.pin_entry.focus_force()

    def dismiss_lock_prompt(self):
        """Dismiss the prompt without unlocking or showing the protected application."""
        if self.current is not None:
            self.dismissed.add(self.current)
            self.status.set("חלון החסימה נסגר. התוכנה נשארת מוסתרת ונעולה.")
            self.finish_prompt()

    def try_unlock(self):
        if self.current is None or self.pin_entry is None: return
        remain=int(self.cooldown_until-time.time())
        if remain>0: self.lock_text.set(f"ניסיונות רבים מדי. אפשר לנסות שוב בעוד {remain+1} שניות."); return
        entered=self.pin_entry.get(); self.pin_entry.delete(0,"end")
        if check_pin(entered,self.cfg.get("pin")): return self.unlock_current()
        self.failed+=1; left=FAILED_LIMIT-self.failed
        if left>0: self.lock_text.set(f"קוד שגוי. נותרו {left} ניסיונות."); return
        self.failed=0; self.cooldown_until=time.time()+COOLDOWN_SECONDS; self.cooldown_tick()

    def cooldown_tick(self):
        if self.pin_entry is None: return
        remain=int(self.cooldown_until-time.time())
        if remain<=0:
            self.pin_entry.configure(state="normal"); self.unlock_btn.configure(state="normal"); self.lock_text.set("אפשר לנסות שוב."); self.pin_entry.focus_force(); return
        self.pin_entry.configure(state="disabled"); self.unlock_btn.configure(state="disabled"); self.lock_text.set(f"ניסיונות רבים מדי. אפשר לנסות שוב בעוד {remain+1} שניות."); self.root.after(250,self.cooldown_tick)

    def unlock_current(self):
        aid = self.current
        app = self.by_id(aid)
        if not app:
            return self.finish_prompt()
        self.unlocked.add(aid)
        write_unlocked(self.unlocked)
        handles = set(self.hidden.get(aid, set()))
        self.hidden[aid] = set()
        self.status.set(f"התוכנה {app['name']} פתוחה עד לסיום ההפעלה הנוכחית.")
        self.finish_prompt()
        if not self.background_prompt_only:
            self.refresh()
        if not self.external_enforcement:
            first = next((hwnd for hwnd in handles if show(hwnd)), None)
            if first and user32.IsWindow(first):
                user32.SetForegroundWindow(first)

    def finish_prompt(self):
        if self.lock_win and self.lock_win.winfo_exists(): self.lock_win.attributes("-topmost",False); self.lock_win.destroy()
        self.lock_win=self.pin_entry=self.unlock_btn=None; self.current=None
        if self.background_prompt_only:
            self.root.after_idle(self.root.destroy)
        else:
            self.root.after(100,self.show_next)

    def monitor(self):
        if self._closing:
            return
        if not self.cfg.get("pin"):
            self.root.after(self.settings()["monitor_ms"], self.monitor)
            return

        procs = processes()
        changed = False
        if self.external_enforcement:
            self.unlocked = read_unlocked()
            status = read_status()
        else:
            status = self.hidden

        prompt_requests = read_prompt_requests() if self.external_enforcement else set()
        handled_prompt_requests = set()
        for app in self.apps():
            aid = str(app["id"])
            now = target_pids(app, procs)
            before = self.last_pids.get(aid, set())
            if aid in self.unlocked and before and not now:
                self.unlocked.discard(aid)
                write_unlocked(self.unlocked)
                self.status.set(f"התוכנה {app['name']} נסגרה וננעלה מחדש אוטומטית.")
                changed = True
            self.last_pids[aid] = set(now)

            if self.external_enforcement:
                handles = set(status.get(aid, set()))
                newly_hidden = handles - self.last_status_windows.get(aid, set())
                if aid in self.dismissed and newly_hidden:
                    self.dismissed.discard(aid)
                self.last_status_windows[aid] = handles
                self.hidden[aid] = handles
            else:
                handles = self.hidden.setdefault(aid, set())
                for hwnd in app_windows(app, False, procs):
                    if hide(hwnd):
                        handles.add(hwnd)
                handles.difference_update({hwnd for hwnd in handles if not user32.IsWindow(hwnd)})

            if not now:
                self.dismissed.discard(aid)
                self.hidden[aid] = set()
                if aid in prompt_requests:
                    handled_prompt_requests.add(aid)
                if self.current == aid:
                    self.finish_prompt()
                    if self.background_prompt_only:
                        return
            elif aid in prompt_requests:
                self.dismissed.discard(aid)
                if aid not in self.unlocked and self.hidden.get(aid):
                    self.enqueue(aid)
                    handled_prompt_requests.add(aid)
            elif aid not in self.unlocked and self.hidden.get(aid):
                self.enqueue(aid)

        if handled_prompt_requests:
            clear_prompt_requests(handled_prompt_requests)

        if not self.background_prompt_only and (changed or time.monotonic() - self._last_refresh > 1.0):
            self.refresh()
            self._last_refresh = time.monotonic()
        if self.lock_win and self.lock_win.winfo_exists():
            self.lock_win.attributes("-topmost", True)
        self.root.after(self.settings()["monitor_ms"], self.monitor)

    def open_settings(self):
        if self._settings_win and self._settings_win.winfo_exists():
            self._settings_win.lift()
            self._settings_win.focus_force()
            return
        win = new_window(self.root)
        self._settings_win = win
        win.title("חוסם התוכנות - הגדרות")
        win.geometry("575x465")
        win.minsize(525, 445)
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", win.destroy)

        frame = ttk.Frame(win, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="הגדרות", font=("Segoe UI", 17, "bold")).pack(anchor="e")
        ttk.Label(frame, text="ההעדפות האלה יישמרו גם להפעלות הבאות.", anchor="e", justify="right").pack(anchor="e", pady=(2, 16))

        opts = self.settings()
        start_var = tk.BooleanVar(value=startup_exists())
        tray_var = tk.BooleanVar(value=opts["close_to_tray"])
        start_hidden_var = tk.BooleanVar(value=opts["start_hidden_at_startup"])
        remove_var = tk.BooleanVar(value=opts["confirm_remove"])
        hotkey_var = tk.BooleanVar(value=opts["enable_global_hotkey"])
        interval_var = tk.StringVar(value=str(opts["monitor_ms"]))

        for title, var in (
            ("הפעלת חוסם התוכנות עם Windows", start_var),
            ("סגירת החלון הראשי תמזער אותו לאזור ההודעות", tray_var),
            ("הפעלה ממוזערת בעת הפעלת Windows", start_hidden_var),
            ("בקשת אישור לפני הסרת תוכנה מהרשימה המוגנת", remove_var),
            ("הפעלת קיצור המקשים Ctrl+Shift+L לנעילת הכול", hotkey_var),
        ):
            ttk.Checkbutton(frame, text=title, variable=var).pack(anchor="e", pady=5)

        interval_row = ttk.Frame(frame)
        interval_row.pack(anchor="e", fill="x", pady=(15, 4))
        ttk.Label(interval_row, text="תדירות בדיקת התוכנות:").pack(side="right", padx=(0, 12))
        interval_box = ttk.Combobox(
            interval_row, textvariable=interval_var, state="readonly",
            values=("250", "350", "500", "1000"), width=9,
        )
        interval_box.pack(side="right")
        ttk.Label(interval_row, text="אלפיות השנייה").pack(side="right", padx=8)
        ttk.Label(
            frame,
            text="מרווח קצר בודק בתדירות גבוהה יותר וצורך יותר מעבד. מומלץ להשתמש ב־350 אלפיות השנייה.",
            wraplength=500,
        ).pack(anchor="e", pady=(4, 18))

        def save_settings():
            enable_startup = bool(start_var.get())
            try:
                set_startup(enable_startup)
            except OSError as exc:
                messagebox.showerror(APP_NAME, f"לא ניתן לשנות את הגדרות ההפעלה של Windows.\n\n{exc}", parent=win)
                return
            new_opts = clean_settings({
                "close_to_tray": tray_var.get(),
                "start_hidden_at_startup": start_hidden_var.get(),
                "confirm_remove": remove_var.get(),
                "enable_global_hotkey": hotkey_var.get(),
                "monitor_ms": interval_var.get(),
            })
            previous_hotkey = bool(self.settings().get("enable_global_hotkey"))
            self.cfg["settings"] = new_opts
            self.cfg["start_with_windows"] = enable_startup
            self.startup_var.set(enable_startup)
            save_config(self.cfg)
            if previous_hotkey != new_opts["enable_global_hotkey"]:
                self.update_global_hotkey()
            self.status.set("ההגדרות נשמרו.")
            win.destroy()
            self._settings_win = None

        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", anchor="w", fill="x")
        ttk.Button(buttons, text="שמירה", command=save_settings).pack(side="right")
        ttk.Button(buttons, text="ביטול", command=win.destroy).pack(side="right", padx=(0, 10))

    def toggle_startup(self):
        enabled=bool(self.startup_var.get())
        try: set_startup(enabled)
        except OSError as e: self.startup_var.set(startup_exists()); return messagebox.showerror(APP_NAME,f"לא ניתן לשנות את הגדרת ההפעלה.\n\n{e}",parent=self.root)
        self.cfg["start_with_windows"]=enabled; save_config(self.cfg); self.status.set("ההפעלה עם Windows הופעלה." if enabled else "ההפעלה עם Windows בוטלה.")

    def open_config_folder(self):
        try:
            APPDATA.mkdir(parents=True, exist_ok=True)
            os.startfile(str(APPDATA))
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"לא ניתן לפתוח את תיקיית ההגדרות.\n\n{exc}", parent=self.root)

    def open_program_folder(self):
        try:
            os.startfile(str(program_dir()))
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"לא ניתן לפתוח את תיקיית התוכנה.\n\n{exc}", parent=self.root)

    def open_github_repository(self):
        open_web_url(GITHUB_REPO_URL, self.root, "מאגר GitHub")

    def open_github_latest_release(self):
        open_web_url(GITHUB_LATEST_RELEASE_URL, self.root, "הגרסה האחרונה ב־GitHub")

    def check_for_updates(self):
        self.status.set("פותח את עמוד הגרסאות ב־GitHub כדי לבדוק אם קיימת גרסה חדשה.")
        open_web_url(GITHUB_RELEASES_URL, self.root, "עמוד הגרסאות ב־GitHub")

    def open_github_releases(self):
        open_web_url(GITHUB_RELEASES_URL, self.root, "עמוד הגרסאות ב־GitHub")

    def open_github_new_issue(self):
        open_web_url(GITHUB_NEW_ISSUE_URL, self.root, "טופס דיווח ב־GitHub")

    def open_github_issues(self):
        open_web_url(GITHUB_ISSUES_URL, self.root, "רשימת התקלות ב־GitHub")

    def copy_github_url(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(GITHUB_REPO_URL)
        self.status.set("כתובת המאגר הועתקה ללוח.")

    def open_help_html(self):
        open_local_document("WindowGuard_Help.html", self.root)

    def open_help_pdf(self):
        open_local_document("WindowGuard_Help.pdf", self.root)

    def about(self):
        win = new_window(self.root)
        win.title(f"אודות {APP_NAME}")
        win.geometry("565x550")
        win.resizable(False, False)
        win.transient(self.root)

        frame = ttk.Frame(win, padding=22)
        frame.pack(fill="both", expand=True)
        try:
            full_icon = tk.PhotoImage(file=str(resource_path("assets/window_guard_icon.png")))
            small_icon = full_icon.subsample(14, 14)
            win._wg_icon_image = small_icon
            ttk.Label(frame, image=small_icon).pack(pady=(0, 6))
        except tk.TclError:
            pass

        ttk.Label(frame, text=APP_NAME, font=("Segoe UI", 19, "bold")).pack()
        ttk.Label(frame, text=f"גרסה {APP_VERSION}").pack(pady=(1, 10))
        ttk.Label(
            frame,
            text="נעילת תוכנות Windows נבחרות באמצעות קוד סודי. כל תוכנה ננעלת מחדש לאחר סגירתה.",
            wraplength=490, justify="center",
        ).pack(pady=(0, 13))
        ttk.Label(frame, text="חוסם התוכנות | מבוסס על Window Guard המקורי מאת Giorgos Xanthopoulos", font=("Segoe UI", 10, "bold")).pack()
        ttk.Label(frame, text="רישיון MIT").pack(pady=(5, 0))
        ttk.Label(frame, text="github.com/hershaleh/window-guard-hebrew").pack(pady=(5, 0))
        ttk.Label(
            frame,
            text="חוסם התוכנות מסתיר חלונות של תוכנות. הוא אינו תחליף לאבטחת חשבון Windows.",
            wraplength=490, justify="center",
        ).pack(pady=(14, 12))
        row = ttk.Frame(frame)
        row.pack(pady=6)
        ttk.Button(row, text="GitHub", command=self.open_github_repository).pack(side="right", padx=4)
        ttk.Button(row, text="פתיחת מדריך העזרה", command=self.open_help_html).pack(side="right", padx=4)
        ttk.Button(row, text="סגירה", command=win.destroy).pack(side="right", padx=4)

    def make_diagnostics_report(self):
        procs = processes()
        lines = [
            f"דוח אבחון של {APP_NAME} {APP_VERSION}", "",
            f"מזהי תוכנות שפתיחתן אושרה: {sorted(self.unlocked)}", "",
        ]
        all_pids = set()
        for i, app in enumerate(self.apps(), 1):
            pids = target_pids(app, procs)
            all_pids.update(pids)
            state = "פתוחה" if str(app["id"]) in self.unlocked else "נעולה"
            lines += [
                f"[{i}] {app['name']}", f"מצב: {state}", f"נתיב: {app['path']}",
                f"מזהי תהליכים תואמים (PID): {sorted(pids) or '(אין)'}", "",
            ]
        lines += ["חלונות גלויים:", "-" * 70]

        @WNDENUMPROC
        def callback(hwnd, _):
            if user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd):
                title = window_title(hwnd).strip()
                pid = window_pid(hwnd)
                if title:
                    exe_name = procs.get(pid, {}).get("name", "?")
                    tag = " <== מוגנת" if pid in all_pids else ""
                    lines.append(
                        f"מזהה תהליך (PID)={pid} | קובץ (EXE)={exe_name} | מזהה חלון (HWND)={int(hwnd)} | כותרת={title}{tag}"
                    )
            return True

        user32.EnumWindows(callback, 0)
        return "\n".join(lines)

    def export_diagnostics(self, report=None):
        if report is None:
            report = self.make_diagnostics_report()
        destination = filedialog.asksaveasfilename(
            parent=self.root,
            title="ייצוא דוח אבחון של חוסם התוכנות",
            defaultextension=".txt",
            initialfile=f"WindowGuard_Diagnostics_v{APP_VERSION}.txt",
            filetypes=[("קובצי טקסט", "*.txt"), ("כל הקבצים", "*.*")],
        )
        if not destination:
            return
        try:
            Path(destination).write_text(report, encoding="utf-8")
            self.status.set(f"דוח האבחון נשמר: {destination}")
            messagebox.showinfo(APP_NAME, "דוח האבחון נשמר.", parent=self.root)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"לא ניתן לשמור את הדוח.\n\n{exc}", parent=self.root)

    def diagnostics(self):
        report = self.make_diagnostics_report()
        win = new_window(self.root)
        win.title(f"אבחון - {APP_NAME}")
        win.geometry("980x600")
        frame = ttk.Frame(win, padding=10)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, wrap="none", font=("Consolas", 10))
        text.pack(fill="both", expand=True)
        text.insert("1.0", report)
        text.configure(state="disabled")
        buttons = ttk.Frame(frame)
        buttons.pack(pady=(8, 0))

        def copy_report():
            win.clipboard_clear()
            win.clipboard_append(report)
            self.status.set("דוח האבחון הועתק.")

        ttk.Button(buttons, text="העתקת הדוח", command=copy_report).pack(side="right", padx=4)
        ttk.Button(buttons, text="שמירה לקובץ TXT...", command=lambda: self.export_diagnostics(report)).pack(side="right", padx=4)
        ttk.Button(buttons, text="סגירה", command=win.destroy).pack(side="right", padx=4)

    def start_tray(self):
        if pystray is None: return
        menu=pystray.Menu(pystray.MenuItem("הצגת חוסם התוכנות",lambda i,x:self.root.after(0,self.show_main),default=True),pystray.MenuItem("נעילת הכול כעת",lambda i,x:self.root.after(0,self.lock_all)),pystray.Menu.SEPARATOR,pystray.MenuItem("יציאה",lambda i,x:self.root.after(0,self.exit_app)))
        self.tray=pystray.Icon("WindowGuard",tray_image(),APP_NAME,menu); threading.Thread(target=self.tray.run,daemon=True).start()

    def show_main(self): self.root.deiconify(); self.root.lift()
    def hide_to_tray(self): self.root.withdraw() if pystray is not None else self.exit_app()
    def uninstall_app(self):
        """Remove startup integration and all persisted protection data."""
        if not messagebox.askyesno(
            APP_NAME,
            "הסרת חוסם התוכנות תמחק לצמיתות את הסיסמה, רשימת התוכנות החסומות וכל ההגדרות מהמחשב.\n\nלהמשיך?",
            icon="warning",
            parent=self.root,
        ):
            return

        pin_record = self.cfg.get("pin")
        if pin_record:
            entered = simpledialog.askstring(
                APP_NAME, "לאישור ההסרה יש להזין את הקוד הסודי:", show="*", parent=self.root
            )
            if entered is None:
                return
            if not check_pin(entered, pin_record):
                messagebox.showerror(APP_NAME, "הקוד הסודי שגוי. ההסרה בוטלה.", parent=self.root)
                return

        try:
            set_startup(False)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"לא ניתן לבטל את ההפעלה האוטומטית.\n\n{exc}", parent=self.root)
            return

        signal_guardian_stop()
        self.hotkey.stop()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass

        cleanup = Path(os.environ.get("TEMP", str(Path.home()))) / f"chosem-uninstall-{uuid.uuid4().hex}.cmd"
        lines = [
            "@echo off",
            "ping 127.0.0.1 -n 3 >nul",
            'sc.exe stop "ChosemHaTochnayotProtection" >nul 2>&1',
            'sc.exe delete "ChosemHaTochnayotProtection" >nul 2>&1',
            f'rmdir /s /q "{APPDATA}"',
        ]
        if getattr(sys, "frozen", False):
            lines.append(f'del /f /q "{Path(sys.executable).resolve()}"')
        lines.append('del /f /q "%~f0"')
        try:
            cleanup.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
            subprocess.Popen(
                ["cmd.exe", "/c", "start", '""', str(cleanup)],
                creationflags=0x00000008 | 0x00000200,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"לא ניתן להפעיל את תהליך ההסרה.\n\n{exc}", parent=self.root)
            return

        self._closing = True
        self.root.destroy()

    def exit_app(self):
        if self._closing:
            return
        self._closing = True
        self.hotkey.stop()
        if self.tray:
            try: self.tray.stop()
            except: pass
        if self.external_enforcement:
            signal_guardian_dormant()
        else:
            for handles in self.hidden.values():
                for hwnd in list(handles): show(hwnd)
        self.root.destroy()

def set_taskbar_app_id():
    """Use a separate Windows identity so the published app icon cache is untouched."""
    try:
        method = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        method.argtypes = [wintypes.LPCWSTR]
        method.restype = ctypes.c_long
        method("Hershaleh.WindowGuard.Hebrew")
    except (OSError, AttributeError):
        pass


def main():
    if getattr(sys, "frozen", False) and "--guardian" in sys.argv:
        import guardian
        sys.argv = [sys.executable, "--watch", str(Path(sys.executable).resolve())]
        raise SystemExit(guardian.main())

    if getattr(sys, "frozen", False) and "--supervised" not in sys.argv:
        if request_guardian_show():
            return
        try:
            subprocess.Popen(
                [str(Path(sys.executable).resolve()), "--guardian"],
                cwd=str(program_dir()), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=0x00000008 | 0x00000200,
            )
        except OSError as exc:
            r = tk.Tk(); r.withdraw()
            messagebox.showerror(APP_NAME, f"לא ניתן להפעיל את מנגנון ההגנה.\n\n{exc}")
            r.destroy()
        return

    if pystray is None:
        r=tk.Tk(); r.withdraw(); messagebox.showerror(APP_NAME,"יש להתקין את החבילות הנדרשות:\n\npython -m pip install pystray pillow"); r.destroy(); return
    set_taskbar_app_id()
    r=tk.Tk()
    apply_window_icon(r)
    try:
        style=ttk.Style(r)
        if "vista" in style.theme_names(): style.theme_use("vista")
    except tk.TclError: pass
    WindowGuard(r,start_hidden="--startup" in sys.argv); r.mainloop()

if __name__ == "__main__": main()
