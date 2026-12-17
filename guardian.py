"""Independent session enforcement and UI recovery for ChosemHaTochnayot.

The background process stays in the interactive user session so it can manage
that session's windows (Windows services in Session 0 cannot do this directly).
It is a recovery/enforcement helper, not a security boundary against an
administrator or a user able to terminate this process.
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

if sys.platform != "win32":
    raise SystemExit("BackgroundSupport runs only on Windows.")

import window_guard as core
from runtime_state import read_status, read_unlocked, write_status, write_unlocked, write_prompt_request

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
EVENT_NAME = "Local\\ChosemHaTochnayotGuardianStop"
DORMANT_EVENT_NAME = "Local\\ChosemHaTochnayotGuardianDormant"
SHOW_EVENT_NAME = "Local\\ChosemHaTochnayotGuardianShow"
PROMPT_EVENT_NAME = "Local\\ChosemHaTochnayotGuardianPrompt"
MUTEX_NAME = "Local\\ChosemHaTochnayotGuardianMutex"
WAIT_OBJECT_0 = 0
INFINITE = 0xFFFFFFFF
ERROR_ALREADY_EXISTS = 183

kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
kernel32.ResetEvent.restype = wintypes.BOOL
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL
kernel32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
kernel32.ReleaseMutex.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD


def enforcement_worker(stop: threading.Event, prompt_event=None) -> None:
    """Hide protected windows independently of the management UI."""
    hidden = read_status()
    last_pids: dict[str, set[int]] = {}
    config = core.load_config()
    try:
        config_stamp = core.CONFIG_FILE.stat().st_mtime
    except OSError:
        config_stamp = 0.0

    while not stop.wait(core.MONITOR_MS / 1000):
        try:
            try:
                stamp = core.CONFIG_FILE.stat().st_mtime
            except OSError:
                stamp = 0.0
            if stamp != config_stamp:
                try:
                    updated = json.loads(core.CONFIG_FILE.read_text(encoding="utf-8"))
                    if isinstance(updated, dict):
                        config = updated
                except (OSError, json.JSONDecodeError):
                    pass
                config_stamp = stamp

            if not config.get("pin"):
                if read_unlocked():
                    write_unlocked(set())
                for handles in hidden.values():
                    for hwnd in handles:
                        core.show(hwnd)
                hidden.clear()
                write_status(hidden)
                continue

            procs = core.processes()
            control = read_unlocked()
            original_control = set(control)
            valid_ids = set()

            for app in config.get("protected_apps", []):
                aid = str(app["id"])
                valid_ids.add(aid)
                now = core.target_pids(app, procs)
                before = last_pids.get(aid, set())

                # A new process lifetime starts locked, even if the previous
                # instance had been unlocked and exited between UI polls.
                if aid in control and before and now and not (before & now):
                    control.discard(aid)
                last_pids[aid] = set(now)

                if not now:
                    control.discard(aid)
                    for hwnd in hidden.get(aid, set()):
                        if core.user32.IsWindow(hwnd):
                            core.show(hwnd)
                    hidden.pop(aid, None)
                    continue

                windows = core.app_windows(app, False, procs)
                if aid in control:
                    for hwnd in hidden.get(aid, set()):
                        if hwnd in windows and core.user32.IsWindow(hwnd):
                            core.show(hwnd)
                    hidden[aid] = set()
                else:
                    handles = hidden.setdefault(aid, set())
                    for hwnd in windows:
                        if core.user32.IsWindowVisible(hwnd):
                            write_prompt_request(aid)
                            if prompt_event:
                                kernel32.SetEvent(prompt_event)
                        if core.hide(hwnd):
                            handles.add(hwnd)
                    handles.intersection_update(
                        {hwnd for hwnd in handles if core.user32.IsWindow(hwnd)}
                    )

            for stale_id in set(hidden) - valid_ids:
                for hwnd in hidden.pop(stale_id):
                    if core.user32.IsWindow(hwnd):
                        core.show(hwnd)

            control.intersection_update(valid_ids)
            if control != original_control:
                write_unlocked(control)
            write_status(hidden)
        except Exception:
            # Keep the enforcement loop alive after transient file/process errors.
            time.sleep(0.2)

    # An intentional exit from the UI stops enforcement and restores windows.
    for handles in hidden.values():
        for hwnd in handles:
            if core.user32.IsWindow(hwnd):
                core.show(hwnd)
    write_status({})


def _wait_for_child_or_stop(child, stop_event) -> bool:
    """Return True when full shutdown was requested."""
    handles = (wintypes.HANDLE * 2)(stop_event, wintypes.HANDLE(int(child._handle)))
    result = kernel32.WaitForMultipleObjects(2, handles, False, INFINITE)
    if result == WAIT_OBJECT_0:
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired: child.terminate()
        return True
    child.wait()
    return kernel32.WaitForSingleObject(stop_event, 0) == WAIT_OBJECT_0


def _new_locked_windows() -> bool:
    """Detect new hidden windows belonging to locked protected applications."""
    try:
        config = json.loads(core.CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(config, dict): return False
    except (OSError, json.JSONDecodeError):
        return False
    unlocked = read_unlocked()
    current = read_status()
    previous = getattr(_new_locked_windows, "previous", {})
    previous_pids = getattr(_new_locked_windows, "previous_pids", {})
    triggered = False
    valid = set()
    for app in config.get("protected_apps", []):
        aid = str(app.get("id", ""))
        if not aid: continue
        valid.add(aid)
        handles = set(current.get(aid, set()))
        old = set(previous.get(aid, set()))
        pids = set(core.target_pids(app))
        old_pids = set(previous_pids.get(aid, set()))
        if aid not in unlocked and ((handles - old) or (pids - old_pids)):
            triggered = True
        previous[aid] = handles
        previous_pids[aid] = pids
    for aid in set(previous) - valid:
        previous.pop(aid, None)
        previous_pids.pop(aid, None)
    _new_locked_windows.previous = previous
    _new_locked_windows.previous_pids = previous_pids
    return triggered


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] != "--watch":
        return 2
    app_path = str(Path(sys.argv[2]).resolve())

    mutex = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    if not mutex: return 3
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(mutex)
        return 0

    stop_event = kernel32.CreateEventW(None, True, False, EVENT_NAME)
    dormant_event = kernel32.CreateEventW(None, True, False, DORMANT_EVENT_NAME)
    show_event = kernel32.CreateEventW(None, True, False, SHOW_EVENT_NAME)
    prompt_event = kernel32.CreateEventW(None, True, False, PROMPT_EVENT_NAME)
    if not stop_event or not dormant_event or not show_event or not prompt_event:
        if stop_event: kernel32.CloseHandle(stop_event)
        if dormant_event: kernel32.CloseHandle(dormant_event)
        if show_event: kernel32.CloseHandle(show_event)
        if prompt_event: kernel32.CloseHandle(prompt_event)
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)
        return 4
    kernel32.ResetEvent(stop_event)
    kernel32.ResetEvent(dormant_event)
    kernel32.ResetEvent(show_event)
    kernel32.ResetEvent(prompt_event)

    enforcement_stop = threading.Event()
    worker = threading.Thread(target=enforcement_worker, args=(enforcement_stop, prompt_event),
                              name="BackgroundSupport-Enforcement", daemon=True)
    worker.start()

    try:
        # Start the visible manager. An intentional exit leaves Guardian active.
        while kernel32.WaitForSingleObject(stop_event, 0) != WAIT_OBJECT_0:
            try:
                child = subprocess.Popen([app_path, "--supervised"], cwd=str(Path(app_path).parent))
            except OSError:
                if kernel32.WaitForSingleObject(stop_event, 5000) == WAIT_OBJECT_0: return 0
                continue

            handles = (wintypes.HANDLE * 4)(
                stop_event, wintypes.HANDLE(int(child._handle)), dormant_event, show_event
            )
            while True:
                result = kernel32.WaitForMultipleObjects(4, handles, False, INFINITE)
                if result == WAIT_OBJECT_0 + 3:
                    kernel32.ResetEvent(show_event)
                    continue
                break
            if result == WAIT_OBJECT_0:
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired: child.terminate()
                return 0
            if result == WAIT_OBJECT_0 + 2:
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired: child.terminate()
            else:
                child.wait()

            # The dormant signal may race with the child process exit.
            if kernel32.WaitForSingleObject(dormant_event, 0) == WAIT_OBJECT_0:
                kernel32.ResetEvent(dormant_event)
                kernel32.ResetEvent(prompt_event)
                break
            if kernel32.WaitForSingleObject(stop_event, 0) == WAIT_OBJECT_0: return 0
            # Unexpected UI crash: restart the manager.
            time.sleep(0.8)
        else:
            return 0

        # No manager window or tray icon. Show only a temporary PIN dialog
        # when a new protected window is detected.
        _new_locked_windows.previous = read_status()
        _new_locked_windows.previous_pids = {
            str(app.get("id", "")): set(core.target_pids(app))
            for app in core.load_config().get("protected_apps", [])
        }
        while kernel32.WaitForSingleObject(stop_event, 0) != WAIT_OBJECT_0:
            if kernel32.WaitForSingleObject(show_event, 0) == WAIT_OBJECT_0:
                kernel32.ResetEvent(show_event)
                kernel32.ResetEvent(prompt_event)
                try:
                    manager = subprocess.Popen([app_path, "--supervised"], cwd=str(Path(app_path).parent))
                except OSError:
                    continue
                manager_handles = (wintypes.HANDLE * 4)(stop_event, wintypes.HANDLE(int(manager._handle)), dormant_event, show_event)
                while True:
                    manager_result = kernel32.WaitForMultipleObjects(4, manager_handles, False, INFINITE)
                    if manager_result == WAIT_OBJECT_0 + 3:
                        kernel32.ResetEvent(show_event)
                        continue
                    break
                if manager_result == WAIT_OBJECT_0:
                    try: manager.wait(timeout=3)
                    except subprocess.TimeoutExpired: manager.terminate()
                    return 0
                manager.wait()
                if kernel32.WaitForSingleObject(dormant_event, 0) == WAIT_OBJECT_0:
                    kernel32.ResetEvent(dormant_event)
                    _new_locked_windows.previous = read_status()
                    _new_locked_windows.previous_pids = {
                        str(app.get("id", "")): set(core.target_pids(app))
                        for app in core.load_config().get("protected_apps", [])
                    }
                continue

            prompt_requested = kernel32.WaitForSingleObject(prompt_event, 0) == WAIT_OBJECT_0
            if prompt_requested or _new_locked_windows():
                kernel32.ResetEvent(prompt_event)
                try:
                    prompt = subprocess.Popen([app_path, "--supervised", "--protected-prompt"],
                                              cwd=str(Path(app_path).parent))
                except OSError:
                    time.sleep(1)
                    continue
                if _wait_for_child_or_stop(prompt, stop_event): return 0
                _new_locked_windows.previous = read_status()
                _new_locked_windows.previous_pids = {
                    str(app.get("id", "")): set(core.target_pids(app))
                    for app in core.load_config().get("protected_apps", [])
                }
            elif kernel32.WaitForSingleObject(stop_event, 150) == WAIT_OBJECT_0:
                return 0
        return 0
    finally:
        enforcement_stop.set()
        worker.join(timeout=3)
        for handles in read_status().values():
            for hwnd in handles:
                if core.user32.IsWindow(hwnd): core.show(hwnd)
        write_status({})
        kernel32.CloseHandle(prompt_event)
        kernel32.CloseHandle(show_event)
        kernel32.CloseHandle(dormant_event)
        kernel32.CloseHandle(stop_event)
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)

if __name__ == "__main__":
    raise SystemExit(main())
