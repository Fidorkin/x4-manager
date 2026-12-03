"""Independent, read-only observations for maintenance; never an interlock."""
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from modules import hardware, network_settings, preflight, klipper_validation, config_check, config_plan, config_editor, system_updates

ROOT = Path(__file__).resolve().parent.parent
MIN_FREE = 512 * 1024**2
PASS = "maintenance_pass"
REVIEW = "maintenance_review"
UNKNOWN = "maintenance_unknown"
NA = "maintenance_na"


def row(key, status, detail=None):
    return {"key": key, "status": status, "detail": detail}


def identity(model):
    data = hardware.report(model)
    return [row("preflight_identity", PASS if data["status"] == "identity_match" else REVIEW, data["status"])]


def runtime():
    checks = preflight.runtime()
    if not checks:
        return [row("maintenance_runtime", UNKNOWN)]
    return [row(c["key"], PASS if c["ok"] is True else REVIEW, c.get("detail"))
            for c in checks]


def configuration():
    data = config_check.inspect_configs(False)
    rows = [row("maintenance_current_cfg", PASS if data["passed"] and not data["issues"] else REVIEW,
                len(data["issues"]))]
    try:
        # No plan export or draft mutation. Missing drafts are not an error.
        drafts = preflight.drafts()
        if not drafts:
            rows.append(row("preflight_drafts", NA, 0))
            return rows
        draft_check = config_check.inspect_configs(True)
        included = set(draft_check["files"])
        ready = all(not d["stale"] and d["path"] in included for d in drafts)
        rows.append(row("preflight_drafts", PASS if ready else REVIEW, len(drafts)))
        rows.append(row("preflight_structure", PASS if draft_check["passed"] and not draft_check["issues"] else REVIEW,
                        len(draft_check["issues"])))
    except (OSError, config_editor.EditorError):
        rows.append(row("preflight_drafts", UNKNOWN))
    return rows


def loaded():
    data = klipper_validation.report()
    return [row(c["key"], PASS if c["ok"] is True else REVIEW)
            for c in data["checks"]] or [row("restart_config", UNKNOWN)]


def updates(version):
    data = system_updates.report(version)
    if data["busy"] is True:
        status = REVIEW
    elif data["status_available"] is True and data["busy"] is False:
        status = PASS
    else:
        status = UNKNOWN
    rows = [row("maintenance_update_idle", status)]
    for item in data["items"]:
        state = item["state"]
        status = (UNKNOWN if state == "system_update_unknown" else REVIEW
                  if state in ("system_update_busy", "system_update_review") else PASS
                  if state in ("system_update_same", "system_update_different", "system_update_candidates") else UNKNOWN)
        rows.append(row(item["name"], status, state))
    return rows


def disk():
    free = shutil.disk_usage(ROOT).free
    return [row("maintenance_free_space", PASS if free >= MIN_FREE else REVIEW, free // (1024**2))]


def guarded(fn):
    try:
        rows = fn()
        if not rows:
            return [row("maintenance_unavailable", UNKNOWN)]
        return rows
    except (OSError, ValueError, TypeError, KeyError, config_editor.EditorError):
        return [row("maintenance_unavailable", UNKNOWN)]


def report(version):
    started = datetime.now(timezone.utc).isoformat()
    settings = network_settings.load_settings()
    model = settings["model"]
    tasks = (("maintenance_identity", lambda: identity(model)),
             ("maintenance_runtime", runtime),
             ("maintenance_configuration", configuration),
             ("restart_title", loaded),
             ("system_update_title", lambda: updates(version)),
             ("maintenance_storage", disk))
    # Independent queries overlap to reduce latency. These are point-in-time
    # observations, not a simultaneous snapshot or a lock on other clients.
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [(name, executor.submit(guarded, fn)) for name, fn in tasks]
        groups = [{"key": name, "checks": list(future.result())} for name, future in futures]
    # Do not silently use the first model if settings changed during the scan.
    if network_settings.load_settings()["model"] != model:
        groups[0]["checks"].append(row("model_changed", REVIEW))
    checks = [c for group in groups for c in group["checks"]]
    return {"model": model, "started_at": started,
            "checked_at": datetime.now(timezone.utc).isoformat(), "groups": groups,
            "observation_passed": bool(checks) and all(c["status"] in (PASS, NA) for c in checks),
            "review_count": sum(c["status"] in (REVIEW, UNKNOWN) for c in checks),
            "can_apply": False, "can_restart": False, "can_flash": False,
            "can_install": False, "can_update": False, "hardware_compatible": False}
