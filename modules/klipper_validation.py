"""Read-only Klipper startup observation and simulated restart state machine.

There is deliberately no command sender or actual restart route.
"""
from datetime import datetime, timezone

from modules import hardware, config_editor as ed, config_plan, preflight

STATES = {"ready", "startup", "shutdown", "error", "disconnected"}


def state(value):
    return value if isinstance(value, str) and value in STATES else "unavailable"


def fingerprint(config):
    if (not isinstance(config, dict) or not config
            or not all(isinstance(k, str) and isinstance(v, dict)
                       and all(isinstance(n, str) and isinstance(x, str) for n, x in v.items())
                       for k, v in config.items())):
        return None
    try:
        return ed.digest(config_plan.canonical(config))
    except (ValueError, TypeError, UnicodeError):
        return None


def assess(server, info, objects, final_server):
    cfg = preflight.obj(objects, "configfile")
    hooks = preflight.obj(objects, "webhooks")
    first = state(server.get("klippy_state"))
    last = state(final_server.get("klippy_state"))
    pstate = state(info.get("state"))
    wstate = state(hooks.get("state"))
    connected = server.get("klippy_connected") is True and final_server.get("klippy_connected") is True
    raw = cfg.get("config")
    digest = fingerprint(raw)
    warnings = cfg.get("warnings")
    count = len(warnings) if isinstance(warnings, list) else None
    pending = cfg.get("save_config_pending")
    pending = pending if type(pending) is bool else None
    message = info.get("state_message")
    checks = [
        {"key": "restart_connection", "ok": connected},
        {"key": "restart_ready", "ok": first == last == pstate == wstate == "ready"},
        {"key": "restart_config", "ok": digest is not None},
        {"key": "restart_pending", "ok": pending is False},
        {"key": "restart_warnings", "ok": count == 0}
    ]
    return {"state": pstate, "webhooks_state": wstate, "server_state": last,
            "state_message": message[:512] if isinstance(message, str) else None,
            "loaded_sha256": digest, "sections": len(raw) if digest else None,
            "save_config_pending": pending, "warning_count": count,
            "checks": checks, "observation_passed": all(c["ok"] for c in checks),
            "loaded_config_verified": False, "restart_observed": False,
            "can_restart": False, "can_apply": False}


def report():
    before = hardware.moonraker("/server/info")
    info = hardware.moonraker("/printer/info")
    objects = preflight.query(("configfile", "webhooks"))
    after = hardware.moonraker("/server/info")
    result = assess(before, info, objects, after)
    result["checked_at"] = datetime.now(timezone.utc).isoformat()
    return result


def simulated_restart(runtime_checks, baseline, expected_digest, observations):
    """Pure state machine for tests, not wired to live restart or HTTP.

    Expect a witnessed startup/disconnect followed by ready, never infer
    a restart from ready alone. The target digest is a simulated fixture,
    not a digest inferred from a live CFG plan.
    """
    if (not runtime_checks or not all(c.get("ok") is True for c in runtime_checks)
            or baseline.get("observation_passed") is not True):
        return "blocked"
    if (not isinstance(expected_digest, str) or len(expected_digest) != 64
            or any(c not in "0123456789abcdef" for c in expected_digest)):
        return "blocked"
    transition = False
    for obs in observations[:20]:
        s = obs.get("state")
        server_state = obs.get("server_state")
        if s in ("error", "shutdown") or server_state in ("error", "shutdown"):
            return "failed"
        if s == "startup" or server_state in ("startup", "disconnected"):
            transition = True
        if not transition or obs.get("observation_passed") is not True:
            continue
        if obs.get("loaded_sha256") != expected_digest:
            return "mismatch"
        return "observed_match"
    return "timeout"
