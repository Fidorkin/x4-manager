"""Read-only local Klipper detection; persist only the user's Manager selection."""
import http.client
import json
import math
from pathlib import Path
import fcntl
import portable as p
from runtime_paths import APP

PROFILE_DIR = Path(__file__).with_name("printer_profiles")
MAX_RESPONSE = 2 * 1024 * 1024

def profiles():
    entries = [p.read(path) for path in sorted(PROFILE_DIR.glob("*.json"))]
    for entry in entries:
        entry["models"].append({"id":"other","name":"Other model"})
    entries.append({"manufacturer":{"id":"other","name":"Other"},"models":[{"id":"other","name":"Other model"}]})
    return entries

def detect(z, entries):
    if type(z) not in (int, float) or z <= 0 or z > 1e9 or not math.isfinite(z):
        return None
    matches = []
    for profile in entries:
        for model in profile["models"]:
            rule = model.get("z_max")
            if not rule:
                continue
            if (("gt" not in rule or z > rule["gt"]) and
                ("lte" not in rule or z <= rule["lte"])):
                matches.append({"manufacturer": profile["manufacturer"]["id"], "model": model["id"]})
    return matches[0] if len(matches) == 1 else None

def read_z():
    conn = http.client.HTTPConnection("127.0.0.1", 7125, timeout=2)
    try:
        conn.request("GET", "/printer/objects/query?configfile=settings", headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return None
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            return None
        z = json.loads(raw)["result"]["status"]["configfile"]["settings"]["stepper_z"]["position_max"]
        return z if type(z) in (int, float) and 0 < z <= 1e9 and math.isfinite(z) else None
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
        return None
    finally:
        conn.close()

def valid(selection, entries):
    return isinstance(selection, dict) and any(
        selection == {"manufacturer": profile["manufacturer"]["id"], "model": model["id"]}
        for profile in entries for model in profile["models"])

def selection_file(app):
    return p.storage(app, "data") / "printer_selection.json"

def state(app, entries=None):
    entries = profiles() if entries is None else entries
    path = selection_file(app)
    selected = None
    if path.exists() or path.is_symlink():
        selected = p.read(path)
        if not valid(selected, entries):
            raise ValueError("Invalid saved printer selection")
    z = read_z()
    detected = detect(z, entries)
    status = "unselected" if selected is None else "other" if selected["model"] == "other" else "unknown" if detected is None else "match" if selected == detected else "mismatch"
    return dict(profiles=entries, selected=selected, detected=detected, z_max=z, status=status)

def handle(handler, lock, save=False):
    try:
        p.require_no_user_restore(APP)
        if save:
            if (handler.headers.get("Origin") != "http://" + handler.headers.get("Host", "") or
                handler.headers.get("X-X4-Action") != "confirm-printer"):
                return handler._send_json(403, {"error":"invalid_origin"})
            size = int(handler.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("Invalid request")
            body = json.loads(handler.rfile.read(size))
            if not isinstance(body, dict) or set(body) != {"manufacturer", "model", "confirm"} or body["confirm"] is not True:
                raise ValueError("Explicit confirmation required")
            selected = {"manufacturer":body["manufacturer"], "model":body["model"]}
            entries = profiles()
            if not valid(selected, entries):
                raise ValueError("Unsupported printer")
            with lock, (p.storage(APP, "temp") / ".lock").open("a") as fd:
                fcntl.flock(fd,fcntl.LOCK_EX)
                p.require_no_user_restore(APP)
                path = selection_file(APP)
                if path.is_symlink() or (path.exists() and not path.is_file()):
                    raise ValueError("Invalid selection path")
                p.write(path, selected)
        return handler._send_json(200, state(APP))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return handler._send_json(409, {"error":"printer_selection_unavailable"})
