"""Read-only preflight for future maintenance. Never authorizes writes."""
import math
from datetime import datetime, timezone
from urllib.parse import urlencode

from modules import hardware, network_settings, config_editor as ed, config_check

MAX_TEMP = 50.0
REQUIRED = ("webhooks", "print_stats", "idle_timeout", "virtual_sdcard", "pause_resume", "heaters")


def obj(status, name):
    item = status.get(name, {})
    return item if isinstance(item, dict) else {}


def query(names):
    response = hardware.moonraker("/printer/objects/query?" + urlencode({n: "" for n in names}))
    status = response.get("status", {})
    return status if isinstance(status, dict) else {}


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def heater_names(status):
    names = obj(status, "heaters").get("available_heaters")
    if (not isinstance(names, list) or not 1 <= len(names) <= 32
            or any(not isinstance(n, str) or not n or len(n) > 128 for n in names)):
        return None
    if len(set(names)) != len(names) or not {"extruder", "heater_bed"}.issubset(names):
        return None
    return sorted(names)


def assess_runtime(status, names, queue):
    checks = []

    def add(key, ok, detail=None):
        checks.append({"key": key, "ok": bool(ok), "detail": detail})

    state = obj(status, "webhooks").get("state")
    add("preflight_klipper", state == "ready", state)
    state = obj(status, "print_stats").get("state")
    add("preflight_print", state in ("standby", "complete", "cancelled"), state)
    state = obj(status, "idle_timeout").get("state")
    # Ready is not proof of no movement. Require Klipper's Idle state.
    add("preflight_idle", state == "Idle", state)
    active = obj(status, "virtual_sdcard").get("is_active")
    add("preflight_sd", active is False, active if type(active) is bool else None)
    paused = obj(status, "pause_resume").get("is_paused")
    add("preflight_pause", paused is False, paused if type(paused) is bool else None)
    jobs = queue.get("queued_jobs")
    state = queue.get("queue_state")
    add("preflight_queue", isinstance(jobs, list) and not jobs and state in ("ready", "paused"),
        {"state": state, "count": len(jobs) if isinstance(jobs, list) else None})
    consistent = names is not None and heater_names(status) == names
    add("preflight_heaters", consistent, len(names) if consistent else None)
    if consistent:
        for name in names:
            h = obj(status, name)
            temp, target, power = h.get("temperature"), h.get("target"), h.get("power")
            ok = (number(temp) and 0 <= temp <= MAX_TEMP
                  and number(target) and target == 0
                  and number(power) and power == 0)
            add("preflight_heater", ok, {"name": name,
                 "temperature": temp if number(temp) else None,
                 "target": target if number(target) else None,
                 "power": power if number(power) else None})
    return checks


def runtime():
    names = heater_names(query(("heaters",)))
    status = query(tuple(dict.fromkeys(REQUIRED + tuple(names or ()))))
    queue = hardware.moonraker("/server/job_queue/status")
    return assess_runtime(status, names, queue)


def drafts():
    listing = ed.list_configs()
    root, _ = ed.config_root()
    if str(root) != listing["root"] or listing["truncated"]:
        raise ed.EditorError("config_changed", 409)
    changed = []
    for item in listing["items"]:
        name = item["path"]
        draft = ed.load_draft(root, name)
        if draft is None:
            continue
        _, sha = ed.read_config(root, name)
        changed.append({"path": name, "stale": draft["base_sha"] != sha,
                        "base_sha": sha, "revision": ed.revision(draft)})
    return changed


def report():
    # Keep runtime checks last so they are as recent as practical.
    checks = []
    model = network_settings.load_settings()["model"]
    identity = hardware.report(model)
    # A missing host identifier is an explicit blocker, not inferred compatibility.
    checks.append({"key": "preflight_identity", "ok": identity["status"] == "identity_match",
                   "detail": identity["status"]})
    changed = []
    try:
        changed = drafts()
        inspection = config_check.inspect_configs(True)
        included = set(inspection["files"])
        checks.append({"key": "preflight_drafts", "ok": bool(changed) and all(
            not d["stale"] and d["path"] in included for d in changed),
            "detail": len(changed)})
        checks.append({"key": "preflight_structure", "ok": inspection["passed"] and not inspection["issues"],
                       "detail": len(inspection["issues"])})
    except (ed.EditorError, OSError):
        checks.append({"key": "preflight_drafts", "ok": False, "detail": None})
        checks.append({"key": "preflight_structure", "ok": False, "detail": None})
    checks.extend(runtime())
    return {"checked_at": datetime.now(timezone.utc).isoformat(),
            "model": model, "checks": checks, "drafts": changed,
            "preliminary_passed": all(c["ok"] for c in checks),
            "can_apply": False, "max_temperature": MAX_TEMP}
