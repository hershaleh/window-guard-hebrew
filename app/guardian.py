"""Independent enforcement loop. Runs visibly in Task Manager, without a window or tray icon."""
from __future__ import annotations
import argparse, os, subprocess, sys, time
from pathlib import Path
import psutil
from .store import load_config, load_runtime, save_runtime
from .windows import running_processes, set_process_windows


def run() -> int:
    if os.name != "nt": return 2
    mutex = __import__("ctypes").windll.kernel32.CreateMutexW(None, True, "Local\\ChosemHaTochnayotGuardianV2")
    if __import__("ctypes").windll.kernel32.GetLastError() == 183: return 0
    seen: dict[str, set[int]] = {}
    while True:
        try:
            config = load_config(); runtime = load_runtime()
            unlocked = set(runtime.get("unlocked", []))
            processes = running_processes()
            live_pids = {pid for pid, _ in processes}
            for app in config.get("apps", []):
                app_id, target = app.get("id"), os.path.normcase(os.path.abspath(app.get("path", "")))
                pids = {pid for pid, path in processes if path == target}
                old = seen.setdefault(app_id, set())
                old.intersection_update(pids)
                if not pids:
                    if app_id in unlocked:
                        unlocked.discard(app_id); runtime["unlocked"] = sorted(unlocked); save_runtime(runtime)
                    continue
                if app_id not in unlocked:
                    for pid in pids: set_process_windows(pid, False)
                    if not old.intersection(pids):
                        command = [sys.executable, "--prompt", app_id] if getattr(sys, "frozen", False) else [sys.executable, "-m", "app.main", "--prompt", app_id]
                        try: subprocess.Popen(command, close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        except OSError: pass
                else:
                    for pid in pids: set_process_windows(pid, True)
                old.update(pids)
            time.sleep(0.35)
        except (OSError, RuntimeError, ValueError):
            time.sleep(1.0)

if __name__ == "__main__": raise SystemExit(run())
