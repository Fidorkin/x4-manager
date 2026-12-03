"""Read-only hardware inventory and explicitly confirmed local identity."""
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request, HTTPRedirectHandler

PASSPORT_FILE = Path(__file__).resolve().parent.parent / "config" / "hardware.json"
BY_ID = Path("/dev/serial/by-id")
SYS_TTY = Path("/sys/class/tty")
DT = Path("/proc/device-tree")
MODELS = {"x4-pro", "x4-plus"}
USB_ID = re.compile(r"[0-9a-f]{4}")


def read_text(path):
    try:
        return path.read_text(errors="replace").replace("\x00", "").strip()[:256]
    except OSError:
        return ""


def inventory():
    devices = []
    try:
        entries = sorted(BY_ID.iterdir())
    except OSError:
        entries = []
    for path in entries:
        if not path.is_symlink():
            continue
        try:
            target = path.resolve(strict=True)
            if not target.is_char_device():
                continue
            device = (SYS_TTY / target.name / "device").resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        for parent in (device, *device.parents):
            vid, pid = read_text(parent / "idVendor"), read_text(parent / "idProduct")
            if USB_ID.fullmatch(vid) and USB_ID.fullmatch(pid):
                devices.append({"by_id": str(path), "device": str(target),
                                "vid": vid, "pid": pid,
                                "serial": read_text(parent / "serial"),
                                "product": read_text(parent / "product")})
                break
    return devices


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def moonraker(path):
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(Request("http://127.0.0.1:7125" + path), timeout=3) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            return {}
        result = json.loads(raw)["result"]
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def identity(device):
    return {key: device[key] for key in ("vid", "pid", "serial")}


def collect():
    devices = inventory()
    info = moonraker("/printer/info")
    settings = moonraker("/printer/objects/query?configfile")
    try:
        cfg = settings["status"]["configfile"]["settings"]
        configured = cfg["mcu"]["serial"]
        if not isinstance(configured, str):
            configured = ""
    except (KeyError, TypeError):
        cfg, configured = {}, ""
    axes = {}
    for axis in ("x", "y", "z"):
        row = cfg.get("stepper_" + axis, {}) if isinstance(cfg, dict) else {}
        if isinstance(row, dict):
            axes[axis] = {k: row[k] for k in ("position_min", "position_max")
                          if type(row.get(k)) in (int, float)}
    # Match the configured primary MCU by its stable by-id path, not ttyACM number.
    matches = [d for d in devices if d["by_id"] == configured and d["serial"]]
    primary = identity(matches[0]) if len(matches) == 1 else None
    return {"host": {"model": read_text(DT / "model"),
                     "serial": read_text(DT / "serial-number")},
            "devices": devices, "primary": primary, "configured_serial": configured,
            "klipper_state": info.get("state", "unavailable"),
            "config_file": info.get("config_file", ""), "axes": axes}


def valid_identity(value):
    return (isinstance(value, dict)
            and all(isinstance(value.get(k), str) and USB_ID.fullmatch(value[k])
                    for k in ("vid", "pid"))
            and isinstance(value.get("serial"), str)
            and 0 < len(value["serial"]) <= 256)


def load_passport():
    try:
        data = json.loads(PASSPORT_FILE.read_text(encoding="utf-8"))
        host = data["host"]
        if (data["schema"] != 1 or data["model"] not in MODELS
                or not isinstance(host, dict)
                or not isinstance(host.get("model"), str) or not host["model"]
                or not isinstance(host.get("serial"), str)
                or not valid_identity(data["primary"])
                or not isinstance(data["confirmed_at"], str)):
            return None
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return None


def assess(snapshot, model, passport):
    host, primary = snapshot["host"], snapshot["primary"]
    reasons = []
    if model not in MODELS:
        reasons.append("select_model")
    if not host["model"]:
        reasons.append("host_unknown")
    if not host["serial"]:
        reasons.append("host_serial_unknown")
    if snapshot["klipper_state"] != "ready":
        reasons.append("klipper_not_ready")
    if not valid_identity(primary):
        reasons.append("primary_unconfirmed")
    if not passport:
        reasons.append("passport_missing")
    else:
        if passport["model"] != model:
            reasons.append("model_changed")
        if passport["host"]["model"] != host["model"]:
            reasons.append("host_changed")
        if passport["host"]["serial"] and not host["serial"]:
            reasons.append("host_identity_unavailable")
        elif passport["host"]["serial"] and passport["host"]["serial"] != host["serial"]:
            reasons.append("host_changed")
        elif not passport["host"]["serial"] and host["serial"]:
            reasons.append("host_identity_new")
        if not any(identity(d) == passport["primary"] for d in snapshot["devices"]):
            reasons.append("previous_mcu_missing")
        if primary and primary != passport["primary"]:
            reasons.append("mcu_changed")
    can_confirm = (model in MODELS and bool(host["model"])
                   and snapshot["klipper_state"] == "ready" and valid_identity(primary))
    if any(r in reasons for r in ("model_changed", "host_changed", "host_identity_new",
                                  "previous_mcu_missing", "mcu_changed")):
        status = "identity_changed"
    elif not can_confirm or "host_identity_unavailable" in reasons:
        status = "identity_incomplete"
    elif not passport:
        status = "identity_unconfirmed"
    elif not host["serial"]:
        status = "mcu_match_only"
    else:
        status = "identity_match"
    token = None
    if can_confirm:
        # Token prevents confirming a different observation after the page was loaded.
        payload = {"model": model, "host": host, "primary": primary,
                   "passport": passport}
        token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return {"status": status, "reasons": list(dict.fromkeys(reasons)),
            "can_confirm": can_confirm, "token": token,
            "model": model, "snapshot": snapshot, "passport": passport,
            "hardware_compatible": False}


def report(model):
    return assess(collect(), model, load_passport())


def confirm(model, token):
    result = report(model)
    if not result["can_confirm"] or not isinstance(token, str) or token != result["token"]:
        raise ValueError("identity_stale")
    snapshot = result["snapshot"]
    data = {"schema": 1, "model": model, "host": snapshot["host"],
            "primary": snapshot["primary"],
            "confirmed_at": datetime.now(timezone.utc).isoformat()}
    PASSPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".hardware-", dir=PASSPORT_FILE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, PASSPORT_FILE)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return assess(snapshot, model, data)
