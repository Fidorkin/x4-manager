"""Local-only settings for opt-in internet access."""
import json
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


def save_settings(data):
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
