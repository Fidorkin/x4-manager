"""Persist only the user's confirmed Manager selection and serve its HTTP API."""
import json
import fcntl
import platform
import portable as p
from runtime_paths import APP
from printer_profiles.catalog import profiles, valid
from printer_profiles.criteria import checks
from printer_profiles.rule_table import read as read_rules
from printer_profiles.detection import detect, evidence_status
from printer_profiles.observations import observation

def selection_file(app):
    data = p.storage(app, "data")
    # 0.48.4 used the qualified filename inadvertently. If it exists it
    # contains the last confirmed choice; keep using it without overwriting
    # or deleting the older file. New installs use the original filename.
    qualified = data / "printer_profiles.printer_selection.json"
    if qualified.exists() or qualified.is_symlink():
        return qualified
    return data / "printer_selection.json"

def state(app, entries=None):
    entries = profiles() if entries is None else entries
    path = selection_file(app)
    selected = None
    if path.exists() or path.is_symlink():
        selected = p.read(path)
        if not valid(selected, entries):
            raise ValueError("Invalid saved printer selection")
    observed = dict(observation(), architecture=platform.machine())
    z = observed["z_max"]
    evidence = evidence_status(observed)
    candidate = detect(z, entries)
    try:
        reports = checks(observed, read_rules(app / "printer_detection"))
        table_status = "available"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        reports = {}
        table_status = "unavailable"
    matches = [model for model, report in reports.items() if report["status"] == "match"]
    detected = {"manufacturer":"artillery","model":matches[0]} if len(matches) == 1 else None
    if table_status != "available":
        evidence = "detection_table_unavailable"
    status = "unselected" if selected is None else "other" if selected["model"] == "other" else "unknown" if detected is None else "match" if selected == detected else "mismatch"
    return dict(profiles=entries, selected=selected, detected=detected, candidate=candidate, z_max=z, status=status, evidence=evidence, observation=observed, checks=reports, table_status=table_status)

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
