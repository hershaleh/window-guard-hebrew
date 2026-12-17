"""Atomic, versioned local configuration storage."""
from __future__ import annotations
import json, os, tempfile
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "ChosemHaTochnayot"
CONFIG = APP_DIR / "config.json"
STATE = APP_DIR / "runtime.json"

def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

def load_config() -> dict:
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != 1: raise ValueError("Unsupported config")
        data.setdefault("apps", [])
        return data
    except FileNotFoundError:
        return {"schema": 1, "pin": None, "apps": [], "start_with_windows": False}
    except (json.JSONDecodeError, ValueError):
        raise RuntimeError(f"קובץ ההגדרות פגום: {CONFIG}")

def save_config(data: dict) -> None:
    data = dict(data); data["schema"] = 1
    _atomic_json(CONFIG, data)

def load_runtime() -> dict:
    try:
        value = json.loads(STATE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {"unlocked": []}
    except (OSError, json.JSONDecodeError):
        return {"unlocked": []}

def save_runtime(data: dict) -> None:
    _atomic_json(STATE, data)
