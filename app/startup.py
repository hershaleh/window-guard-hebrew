"""Per-user Windows logon startup registration."""
from __future__ import annotations
import os, subprocess

VALUE_NAME = "ChosemHaTochnayotGuardian"
RUN_KEY = r"Software\\Microsoft\\Windows\\CurrentVersion\\Run"

def build_startup_command(executable: str) -> str:
    return subprocess.list2cmdline([os.path.abspath(executable), "--guardian"])

def set_startup_enabled(enabled: bool, executable: str) -> None:
    if os.name != "nt":
        raise OSError("הפעלה אוטומטית זמינה רק ב-Windows")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, build_startup_command(executable))
        else:
            try: winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError: pass
