"""Single-instance enforcement loop with explicit shutdown signaling."""
from __future__ import annotations
import ctypes, ctypes.wintypes, os, subprocess, sys, time
from .store import load_config, load_runtime, save_runtime
from .windows import running_processes, set_process_windows

MUTEX_NAME = "Local\\ChosemHaTochnayotGuardianV2"
STOP_EVENT_NAME = "Local\\ChosemHaTochnayotGuardianStopV2"
ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0

def newly_detected_pids(current_pids: set[int], already_prompted: set[int]) -> list[int]:
    """Return PIDs that need a prompt, remembering only currently live PIDs."""
    already_prompted.intersection_update(current_pids)
    new_pids = sorted(current_pids - already_prompted)
    already_prompted.update(new_pids)
    return new_pids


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
    runtime = load_runtime()
    if runtime.get("unlocked"):
        runtime["unlocked"] = []; save_runtime(runtime)
    prompted: dict[str, set[int]] = {}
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
                    pids = {pid for pid, path in processes if path == target}
                    already_prompted = prompted.setdefault(app_id, set())
                    if not pids:
                        if app_id in unlocked:
                            unlocked.discard(app_id); runtime["unlocked"] = sorted(unlocked); save_runtime(runtime)
                        continue
                    if app_id in unlocked:
                        for pid in pids: set_process_windows(pid, True)
                        continue
                    for pid in pids: set_process_windows(pid, False)
                    # One prompt per newly launched process; a later launch is prompted again.
                    for pid in newly_detected_pids(pids, already_prompted):
                        command = ([sys.executable, "--prompt", app_id] if getattr(sys, "frozen", False)
                                   else [sys.executable, "-m", "app.main", "--prompt", app_id])
                        try: subprocess.Popen(command, close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        except OSError: pass  # Fail closed: keep the process window hidden.
                for stale in set(prompted) - configured_ids: prompted.pop(stale, None)
                time.sleep(0.30)
            except (OSError, RuntimeError, ValueError, KeyError): time.sleep(1.0)
    finally:
        kernel.CloseHandle(stop_event); kernel.ReleaseMutex(mutex); kernel.CloseHandle(mutex)
    return 0

if __name__ == "__main__": raise SystemExit(run())
