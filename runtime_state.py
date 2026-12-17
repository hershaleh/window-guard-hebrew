"""Atomic, small-file IPC shared by the UI and the session enforcement process."""
from __future__ import annotations

import json
import os
from pathlib import Path

APPDATA = Path(os.environ.get("APPDATA", str(Path.home()))) / "WindowGuard"
CONTROL_FILE = APPDATA / "control.json"
STATUS_FILE = APPDATA / "status.json"


def _read(path: Path, fallback):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else fallback
    except (OSError, json.JSONDecodeError, TypeError):
        return fallback


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def read_unlocked(path: Path = CONTROL_FILE) -> set[str]:
    value = _read(path, {})
    items = value.get("unlocked", [])
    return {str(item) for item in items if isinstance(item, (str, int))} if isinstance(items, list) else set()


def write_unlocked(items, path: Path = CONTROL_FILE) -> None:
    _write(path, {"version": 1, "unlocked": sorted({str(item) for item in items})})


def read_status(path: Path = STATUS_FILE) -> dict[str, set[int]]:
    value = _read(path, {})
    raw = value.get("hidden_windows", {})
    result = {}
    if isinstance(raw, dict):
        for key, handles in raw.items():
            if isinstance(handles, list):
                result[str(key)] = {int(hwnd) for hwnd in handles if isinstance(hwnd, int) and hwnd > 0}
    return result


def write_status(hidden: dict[str, set[int]], path: Path = STATUS_FILE) -> None:
    normalized = {
        str(key): sorted({int(hwnd) for hwnd in handles if int(hwnd) > 0})
        for key, handles in hidden.items() if handles
    }
    current = read_status(path)
    if current == {key: set(value) for key, value in normalized.items()}:
        return
    _write(path, {"version": 1, "hidden_windows": normalized})


PROMPT_FILE = APPDATA / "prompt_requests.json"


def read_prompt_requests(path: Path = PROMPT_FILE) -> set[str]:
    value = _read(path, {})
    items = value.get("requested", [])
    return {str(item) for item in items if isinstance(item, (str, int))} if isinstance(items, list) else set()


def write_prompt_request(app_id: str, path: Path = PROMPT_FILE) -> None:
    requested = read_prompt_requests(path)
    requested.add(str(app_id))
    _write(path, {"version": 1, "requested": sorted(requested)})


def clear_prompt_requests(items=None, path: Path = PROMPT_FILE) -> None:
    if items is None:
        _write(path, {"version": 1, "requested": []})
        return
    requested = read_prompt_requests(path) - {str(item) for item in items}
    _write(path, {"version": 1, "requested": sorted(requested)})
