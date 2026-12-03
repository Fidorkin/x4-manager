"""Read existing local update metadata, never refresh repositories or install."""
import platform
from datetime import datetime, timezone

from modules import hardware, network_settings

NAMES = ("system", "klipper", "moonraker", "fluidd")
MAX_PACKAGES = 100


def text(value):
    return value[:512] if isinstance(value, str) and value else None


def messages(value):
    if not isinstance(value, list):
        return None
    return [s[:512] for s in value[:20] if isinstance(s, str)]


def flag(value):
    return value if type(value) is bool else None


def assess(status, installed, component):
    versions = status.get("version_info")
    available = isinstance(versions, dict)
    if not available:
        versions = {}
    busy = flag(status.get("busy"))
    items = []
    for name in NAMES:
        info = versions.get(name)
        configured = isinstance(info, dict)
        if not configured:
            info = {}
        local = text(info.get("version"))
        remote = text(info.get("remote_version"))
        valid = flag(info.get("is_valid"))
        dirty = flag(info.get("is_dirty"))
        warnings = messages(info.get("warnings"))
        anomalies = messages(info.get("anomalies"))
        count = info.get("package_count")
        count = count if type(count) is int and count >= 0 else None
        packages = info.get("package_list")
        names = [p[:160] for p in packages[:MAX_PACKAGES] if isinstance(p, str)] if isinstance(packages, list) else []
        if not available or not configured:
            state = "system_update_unknown"
        elif busy is True:
            state = "system_update_busy"
        elif busy is None:
            state = "system_update_unknown"
        elif valid is False or dirty is True or info.get("corrupt") is True or warnings or anomalies:
            state = "system_update_review"
        elif name == "system":
            state = "system_update_unknown" if count is None else (
                "system_update_candidates" if count else "system_update_same")
        elif valid is not True or (info.get("configured_type") == "git_repo" and dirty is not False):
            state = "system_update_unknown"
        elif not local or not remote or local.lower() in ("unknown", "?") or remote.lower() in ("unknown", "?"):
            state = "system_update_unknown"
        else:
            current_hash, remote_hash = text(info.get("current_hash")), text(info.get("remote_hash"))
            state = "system_update_different" if (local != remote or
                    (current_hash and remote_hash and current_hash != remote_hash)) else "system_update_same"
        items.append({"name": name, "configured": configured,
                      "installed": installed.get(name) or local,
                      "cached_version": local, "cached_remote": remote,
                      "state": state, "valid": valid, "dirty": dirty,
                      "channel": text(info.get("channel")), "type": text(info.get("configured_type")),
                      "warnings": warnings, "anomalies": anomalies,
                      "package_count": count if name == "system" else None,
                      "packages": names if name == "system" else [],
                      "package_list_truncated": name == "system" and isinstance(packages, list) and len(packages) > MAX_PACKAGES,
                      "can_update": False})
    return {"component": component, "status_available": available, "busy": busy,
            "items": items, "cached_only": True, "can_update": False}


def report(manager_version):
    printer = hardware.moonraker("/printer/info")
    server = hardware.moonraker("/server/info")
    components = server.get("components")
    component = "update_manager" in components if isinstance(components, list) else None
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    installed = {"system": text(release.get("PRETTY_NAME")), "klipper": text(printer.get("software_version")),
                 "moonraker": text(server.get("moonraker_version")), "fluidd": None}
    # The documented default is refresh=false. Explicitly request false for
    # compatibility with older Moonraker servers. No POST or refresh endpoints.
    status = hardware.moonraker("/machine/update/status?refresh=false") if component is not False else {}
    result = assess(status, installed, component)
    result.update({"manager_version": manager_version, "kernel": platform.release(),
                   "architecture": platform.machine(), "online": network_settings.load_settings()["online"],
                   "checked_at": datetime.now(timezone.utc).isoformat()})
    return result
