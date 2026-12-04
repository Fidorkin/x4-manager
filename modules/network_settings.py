"""Local-only settings for opt-in internet access."""
import fcntl
import json
from contextlib import contextmanager
import os
import tempfile
from pathlib import Path

MODELS = {"": "Unknown", "x4-pro": "Sidewinder X4 Pro",
          "x4-plus": "Sidewinder X4 Plus"}
SETTINGS_FILE = Path(__file__).resolve().parent.parent / "config" / "network.json"


def validate_settings(data):
    if (not isinstance(data, dict) or type(data.get("online")) is not bool
            or not isinstance(data.get("model"), str)
            or data["model"] not in MODELS):
        raise ValueError("invalid_settings")
    return {"online": data["online"], "model": data["model"]}


def load_settings():
    try:
        return validate_settings(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        # Missing or corrupt settings never enable network requests.
        return {"online": False, "model": ""}


def _write_settings(data):
    data = validate_settings(data)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".network-", dir=SETTINGS_FILE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, SETTINGS_FILE)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return data



@contextmanager
def settings_lock():
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(SETTINGS_FILE.parent / ".network.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def save_settings(data):
    with settings_lock():
        return _write_settings(data)


class SettingsConflict(ValueError):
    pass


def update_settings(data):
    if not isinstance(data, dict):
        raise ValueError("invalid_settings")
    action = data.get("action")
    if action is None:
        return save_settings(data)
    if action not in ("mode", "model"):
        raise ValueError("invalid_settings")
    with settings_lock():
        current = load_settings()
        field = "online" if action == "mode" else "model"
        expected = data.get("expected")
        value = data.get(field)
        if type(expected) is not type(current[field]) or type(value) is not type(current[field]):
            raise ValueError("invalid_settings")
        if action == "mode" and data.get("confirm") is not True:
            raise ValueError("invalid_settings")
        if expected != current[field]:
            raise SettingsConflict("settings_changed")
        return _write_settings({**current, field: value})
