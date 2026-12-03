"""Read-only assessment of possible equipment changes after eMMC transfer.

USB inventory is independent of Klipper being ready. No new board is
identified by VID/PID alone and no firmware or configuration is selected.
"""
from modules import hardware


def assess(report):
    snapshot = report["snapshot"]
    passport = report["passport"]
    model = report["model"]
    host = snapshot["host"]
    devices = [d for d in snapshot["devices"] if hardware.valid_identity(d)]
    configured = snapshot["configured_serial"]
    old = passport["primary"] if passport else None
    old_matches = [d for d in devices if hardware.identity(d) == old]
    by_id = isinstance(configured, str) and configured.startswith("/dev/serial/by-id/")
    configured_matches = [d for d in devices if by_id and d.get("by_id") == configured]
    candidates = []
    for d in devices[:64]:
        if not isinstance(d.get("by_id"), str):
            continue
        candidates.append({"by_id": d["by_id"], "vid": d["vid"], "pid": d["pid"],
                           "previous": hardware.identity(d) == old,
                           "configured": by_id and d["by_id"] == configured})
    if not passport:
        situation = "transfer_no_baseline"
    elif report["status"] == "identity_changed":
        situation = "transfer_possible_change"
    elif report["status"] == "identity_match":
        situation = "transfer_identity_match"
    elif report["status"] == "mcu_match_only":
        situation = "transfer_mcu_only"
    else:
        situation = "transfer_unresolved"

    # No absence of a USB device proves that eMMC was moved. A cable,
    # disabled controller or failed power supply can produce the same result.
    checks = [
        {"key": "transfer_saved_model", "value": passport["model"] if passport else None},
        {"key": "transfer_selected_model", "value": model or None},
        {"key": "transfer_previous_mcu", "value":
            ("transfer_present" if len(old_matches) == 1 else
             "transfer_multiple" if len(old_matches) > 1 else
             "transfer_not_seen") if passport else None},
        {"key": "transfer_configured_port", "value":
            ("transfer_present" if len(configured_matches) == 1 else
             "transfer_multiple" if len(configured_matches) > 1 else
             "transfer_not_seen") if by_id else None},
        {"key": "transfer_host_serial", "value": "transfer_present" if host.get("serial") else None},
        {"key": "transfer_klipper", "value": snapshot.get("klipper_state")},
    ]
    steps = []
    if situation != "transfer_identity_match":
        steps.append({"key": "transfer_step_stop", "href": None})
    steps.append({"key": "transfer_step_model", "href": "/settings"})
    if not passport or situation != "transfer_identity_match" or not by_id or len(configured_matches) != 1:
        steps.append({"key": "transfer_step_usb", "href": "/hardware"})
    steps.extend([
        {"key": "transfer_step_cfg", "href": "/configuration"},
        {"key": "transfer_step_firmware", "href": "/firmware"},
        {"key": "transfer_step_display", "href": "/display"},
        {"key": "transfer_step_maintenance", "href": "/maintenance"},
    ])
    if situation != "transfer_identity_match":
        steps.append({"key": "transfer_step_passport", "href": None})
    return {"situation": situation, "checks": checks, "candidates": candidates,
            "inventory_truncated": len(devices) > 64, "steps": steps,
            "physical_model_detected": False, "transfer_confirmed": False,
            "firmware_required": None, "hardware_compatible": False,
            "can_apply": False, "can_flash": False, "can_restart": False}


def attach(report):
    return {**report, "transfer": assess(report)}
