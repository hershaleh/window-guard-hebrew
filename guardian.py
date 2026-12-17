"""Independent watchdog for ChosemHaTochnayot.

This process is deliberately separate from the user interface. If the UI is
terminated unexpectedly (including via Task Manager), it is started again.
This is a recovery mechanism, not a security boundary against an administrator.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

if sys.platform != "win32":
    raise SystemExit("Chosem Guardian runs only on Windows.")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
EVENT_NAME = "Local\\ChosemHaTochnayotGuardianStop"
MUTEX_NAME = "Local\\ChosemHaTochnayotGuardianMutex"
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
INFINITE = 0xFFFFFFFF
ERROR_ALREADY_EXISTS = 183

kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
kernel32.ResetEvent.restype = wintypes.BOOL
kernel32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.ReleaseMutex.restype = wintypes.BOOL


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] != "--watch":
        return 2
    app_path = sys.argv[2]

    mutex = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    if not mutex:
        return 3
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(mutex)
        return 0

    stop_event = kernel32.CreateEventW(None, True, False, EVENT_NAME)
    if not stop_event:
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)
        return 4
    # A previous crashed guardian may have left the named manual-reset event signaled.
    # This guardian owns the singleton mutex, so resetting it here is race-safe.
    if not kernel32.ResetEvent(stop_event):
        kernel32.CloseHandle(stop_event)
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)
        return 6

    try:
        while True:
            try:
                child = subprocess.Popen([app_path, "--supervised"], cwd=None)
            except OSError:
                # Do not spin continuously if the application was moved or removed.
                handles = (wintypes.HANDLE * 1)(stop_event)
                if kernel32.WaitForMultipleObjects(1, handles, False, 5000) == WAIT_OBJECT_0:
                    return 0
                continue

            handles = (wintypes.HANDLE * 2)(
                stop_event,
                wintypes.HANDLE(int(child._handle)),
            )
            result = kernel32.WaitForMultipleObjects(2, handles, False, INFINITE)

            if result == WAIT_OBJECT_0:
                # Intentional exit requested by the UI.
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.terminate()
                return 0

            if result == WAIT_OBJECT_0 + 1:
                # The UI exited without requesting shutdown. Relaunch it.
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                if kernel32.WaitForSingleObject(stop_event, 0) == WAIT_OBJECT_0:
                    return 0
                time.sleep(0.8)
                continue

            # An unexpected wait failure: stop rather than spin or leave ambiguity.
            return 5
    finally:
        kernel32.CloseHandle(stop_event)
        kernel32.ReleaseMutex(mutex)
        kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    raise SystemExit(main())
