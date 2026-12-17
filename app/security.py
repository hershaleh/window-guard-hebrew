"""PIN hashing and verification."""
from __future__ import annotations
import hashlib, hmac, os

_ITERATIONS = 310_000

def hash_pin(pin: str, salt: bytes | None = None) -> dict[str, str | int]:
    if not pin.isdigit() or not 4 <= len(pin) <= 12:
        raise ValueError("PIN must contain 4–12 digits")
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, _ITERATIONS)
    return {"salt": salt.hex(), "digest": digest.hex(), "iterations": _ITERATIONS}

def verify_pin(pin: str, record: dict) -> bool:
    try:
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(record["salt"]), int(record["iterations"]))
        return hmac.compare_digest(digest.hex(), record["digest"])
    except (KeyError, TypeError, ValueError):
        return False
