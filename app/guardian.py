"""Single-instance enforcement loop with explicit shutdown signaling."""
from __future__ import annotations
import ctypes, ctypes.wintypes, os, subprocess, sys, time
from .store import load_config, load_runtime, save_runtime
from .windows import running_processes, set_process_windows

MUTEX_NAME = "Local\\ChosemHaTochnayotGuardianV2"
STOP_EVENT_NAME = "Local\\ChosemHaTochnayotGuardianStopV2"
ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0

def live_unlocked_app_ids(config: dict, unlocked: set[str], processes: list[tuple[int, str]]) -> set[str]:
    """Keep an unlock only while that app already has a live process session."""
    running_paths = {os.path.normcase(os.path.abspath(path)) for _, path in processes}
    return {
        item["id"] for item in config.get("apps", [])
        if item.get("id") in unlocked and item.get("path")
        and os.path.normcase(os.path.abspath(item["path"])) in running_paths
    }


def app_prompt_transition(current_pids: set[int], prompt_session_active: bool) -> tuple[bool, bool]:
    """Return whether to show one prompt for this app session and the next state."""
    if not current_pids:
        return False, False
    if not prompt_session_active:
        return True, True
    return False, True


def run() -> int:
    if os.name != "nt": return 2
    kernel = ctypes.windll.kernel32
    handle = ctypes.wintypes.HANDLE
    kernel.CreateMutexW.argtypes = [handle, ctypes.wintypes.BOOL, ctypes.wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = handle
    kernel.CreateEventW.argtypes = [handle, ctypes.wintypes.BOOL, ctypes.wintypes.BOOL, ctypes.wintypes.LPCWSTR]
    kernel.CreateEventW.restype = handle
    kernel.GetLastError.restype = ctypes.wintypes.DWORD
    kernel.CloseHandle.argtypes = [handle]
    kernel.SetEvent.argtypes = [handle]
    kernel.ReleaseMutex.argtypes = [ctypes.wintypes.HANDLE]
    kernel.WaitForSingleObject.argtypes = [ctypes.wintypes.HANDLE, ctypes.wintypes.DWORD]
    mutex = kernel.CreateMutexW(None, True, MUTEX_NAME)
    if not mutex: return 3
    if kernel.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel.CloseHandle(mutex); return 0
    stop_event = kernel.CreateEventW(None, True, False, STOP_EVENT_NAME)
    if not stop_event:
        kernel.CloseHandle(mutex); return 4
    # Preserve manager-authorized apps that are already running; discard only
    # stale unlocks whose processes have ended while Guardian was offline.
    runtime = load_runtime()
    startup_config = load_config()
    runtime["unlocked"] = sorted(live_unlocked_app_ids(startup_config, set(runtime.get("unlocked", [])), running_processes()))
    save_runtime(runtime)
    prompted_apps: set[str] = set()
    tracked_targets: dict[str, str] = {}
    try:
        while kernel.WaitForSingleObject(stop_event, 0) != WAIT_OBJECT_0:
            try:
                config = load_config(); runtime = load_runtime(); unlocked = set(runtime.get("unlocked", []))
                processes = running_processes(); configured_ids = set()
                for app in config.get("apps", []):
                    app_id, target_path = app.get("id"), app.get("path")
                    if not app_id or not target_path: continue
                    configured_ids.add(app_id)
                    target = os.path.normcase(os.path.abspath(target_path))
                    previous_target = tracked_targets.get(app_id)
                    if previous_target and previous_target != target:
                        for pid, path in processes:
                            if path == previous_target: set_process_windows(pid, True)
                        prompted_apps.discard(app_id)
                    tracked_targets[app_id] = target
                    pids = {pid for pid, path in processes if path == target}
                    if not pids:
                        prompted_apps.discard(app_id)
                        if app_id in unlocked:
                            unlocked.discard(app_id); runtime["unlocked"] = sorted(unlocked); save_runtime(runtime)
                        continue
                    if app_id in unlocked:
                        for pid in pids: set_process_windows(pid, True)
                        continue
                    for pid in pids: set_process_windows(pid, False)
                    # One prompt for the entire app session (not for every helper process).
                    show_prompt, active = app_prompt_transition(pids, app_id in prompted_apps)
                    if active: prompted_apps.add(app_id)
                    if show_prompt:
                        command = ([sys.executable, "--prompt", app_id] if getattr(sys, "frozen", False)
                                   else [sys.executable, "-m", "app.main", "--prompt", app_id])
                        try: subprocess.Popen(command, close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        except OSError:
                            prompted_apps.discard(app_id)  # Retry while the app remains locked.
                for stale in set(tracked_targets) - configured_ids:
                    old_target = tracked_targets.pop(stale)
                    prompted_apps.discard(stale)
                    for pid, path in processes:
                        if path == old_target: set_process_windows(pid, True)
                    if stale in unlocked:
                        unlocked.discard(stale); runtime["unlocked"] = sorted(unlocked); save_runtime(runtime)
                prompted_apps.intersection_update(configured_ids)
                time.sleep(0.30)
            except (OSError, RuntimeError, ValueError, KeyError): time.sleep(1.0)
    finally:
        # Never leave a process hidden after the Guardian is stopped.
        try:
            targets = set(tracked_targets.values())
            for pid, path in running_processes():
                if path in targets: set_process_windows(pid, True)
        except (OSError, RuntimeError):
            pass
        kernel.CloseHandle(stop_event); kernel.ReleaseMutex(mutex); kernel.CloseHandle(mutex)
    return 0

if __name__ == "__main__": raise SystemExit(run())
