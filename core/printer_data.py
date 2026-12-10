"""Collect on-demand X4 host, Klipper, and print-history snapshots."""

from __future__ import annotations

import http.client
import json
import math
import platform
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import urlencode

from adapters.linux.debian_family import DebianFamilyAdapter
from api_server import read_root_filesystem
from host_report import DEVICE_TREE_MODEL, read_os_release, read_text


SECTIONS = ("system", "printer", "statistics")
MAX_RESPONSE_BYTES = 256 * 1024
SERVICES = ("klipper", "moonraker", "makerbase-client", "nginx")
OBJECT_FIELDS = {
    "mcu": ("mcu_version",),
    "toolhead": ("homed_axes",),
    "extruder": ("temperature", "target"),
    "heater_bed": ("temperature", "target"),
    "fan": ("speed", "rpm"),
    "probe": ("last_query", "last_z_result"),
    "print_stats": ("state", "total_duration", "print_duration", "filament_used"),
}
NAMED_FIELDS = {
    "mcu": OBJECT_FIELDS["mcu"],
    "heater_generic": OBJECT_FIELDS["extruder"],
    "temperature_sensor": ("temperature",),
    "temperature_fan": ("temperature", "target", "speed", "rpm"),
    "heater_fan": OBJECT_FIELDS["fan"],
    "controller_fan": OBJECT_FIELDS["fan"],
    "fan_generic": OBJECT_FIELDS["fan"],
    "filament_switch_sensor": ("enabled", "filament_detected"),
    "filament_motion_sensor": ("enabled", "filament_detected"),
}
OBJECT_NAME = re.compile(r"[A-Za-z0-9_]+(?: [A-Za-z0-9_.-]+)?")
TOTALS = {
    "total_jobs": "total_jobs",
    "total_time": "total_job_time_seconds",
    "total_print_time": "total_print_time_seconds",
    "total_filament_used": "total_filament_used_mm",
    "longest_job": "longest_job_seconds",
    "longest_print": "longest_print_seconds",
}


def _moonraker_get(path: str) -> dict[str, Any]:
    # The fixed loopback connection does not use proxies or follow redirects.
    connection = http.client.HTTPConnection("127.0.0.1", 7125, timeout=2)
    try:
        connection.request("GET", path, headers={"Accept": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            return {"status": "unavailable", "reason": "http_{}".format(response.status)}
        body = response.read(MAX_RESPONSE_BYTES + 1)
    except (OSError, http.client.HTTPException):
        return {"status": "unavailable", "reason": "connection_failed"}
    finally:
        connection.close()
    if len(body) > MAX_RESPONSE_BYTES:
        return {"status": "unavailable", "reason": "response_too_large"}
    try:
        payload = json.loads(body)
    except (UnicodeError, ValueError):
        payload = None
    if isinstance(payload, dict) and isinstance(payload.get("result"), dict):
        return {"status": "available", "data": payload["result"]}
    return {"status": "unavailable", "reason": "unexpected_response"}


def _fields(data: Any, keys: Iterable[str]) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    values = {}
    for key in keys:
        value = data.get(key)
        if type(value) in (str, bool, int) or (type(value) is float and math.isfinite(value)):
            values[key] = value
    return values


def _read_sysfs(directory: Path, pattern: str,
                attributes: dict[str, str], required: tuple[str, ...]) -> Optional[list[dict[str, Any]]]:
    if not directory.is_dir():
        return None
    devices = []
    for path in sorted(directory.glob(pattern)):
        values = {name: read_text(path / file) for name, file in attributes.items()}
        if all(values[name] for name in required):
            devices.append(dict(values, device=path.name))
    return devices


def _system_snapshot() -> dict[str, Any]:
    os_release = read_os_release()
    uptime = (read_text(Path("/proc/uptime")) or "").split()
    load = (read_text(Path("/proc/loadavg")) or "").split()
    memory = {}
    for line in (read_text(Path("/proc/meminfo")) or "").splitlines():
        match = re.fullmatch(r"(MemTotal|MemAvailable):\s+([0-9]+) kB", line)
        if match:
            memory[match[1]] = int(match[2]) * 1024
    linux = DebianFamilyAdapter()
    services = {
        unit: _fields(linux.read_service_state(unit + ".service"),
                      ("load_state", "active_state", "observation"))
        for unit in SERVICES
    }
    return {
        "linux": {
            "os": os_release.get("PRETTY_NAME") or os_release.get("NAME"),
            "version": os_release.get("VERSION_ID"),
            "kernel": platform.release(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "uptime_seconds": float(uptime[0]) if uptime else None,
            "load_average_1_5_15": [float(value) for value in load[:3]] if len(load) >= 3 else None,
            "memory_bytes": memory,
            "root_filesystem": read_root_filesystem(),
            "services": services,
        },
        "devices": {
            "device_tree_model": read_text(DEVICE_TREE_MODEL),
            "usb": _read_sysfs(Path("/sys/bus/usb/devices"), "*-?*", {"vendor_id": "idVendor", "product_id": "idProduct"},
                               ("vendor_id", "product_id")),
            "mmc": _read_sysfs(Path("/sys/block"), "mmcblk[0-9]*",
                               {"type": "device/type", "size_512_byte_sectors": "size"}, ("type",)),
        },
    }


def _api_fields(path: str, keys: tuple[str, ...]) -> dict[str, Any]:
    response = _moonraker_get(path)
    if response["status"] == "available":
        response["data"] = _fields(response["data"], keys)
    return response


def _klipper_objects() -> dict[str, Any]:
    response = _moonraker_get("/printer/objects/list")
    if response["status"] != "available":
        return response
    names = response["data"].get("objects")
    if not isinstance(names, list):
        return {"status": "unavailable", "reason": "unexpected_response"}
    selected = {}
    for name in names:
        if not isinstance(name, str) or len(name) > 80 or not OBJECT_NAME.fullmatch(name):
            continue
        category, separator, _ = name.partition(" ")
        fields = NAMED_FIELDS.get(category) if separator else OBJECT_FIELDS.get(name)
        if fields:
            selected[name] = fields
    ordered = sorted(selected, key=lambda name: (name not in OBJECT_FIELDS, name))
    query = [(name, ",".join(selected[name])) for name in ordered[:32]]
    if not query:
        return {"status": "available", "data": {}}
    response = _moonraker_get("/printer/objects/query?" + urlencode(query))
    if response["status"] != "available":
        return response
    status = response["data"].get("status")
    if not isinstance(status, dict):
        return {"status": "unavailable", "reason": "unexpected_response"}
    response["data"] = {name: _fields(status[name], selected[name])
                        for name, _ in query if isinstance(status.get(name), dict)}
    if len(ordered) > len(query):
        response["omitted_object_count"] = len(ordered) - len(query)
    return response


def _printer_snapshot() -> dict[str, Any]:
    moonraker = _api_fields("/server/info", ("moonraker_version", "klippy_connected", "klippy_state"))
    snapshot = {"moonraker": moonraker}
    if moonraker["status"] == "available":
        snapshot["klipper"] = _api_fields("/printer/info", ("software_version", "state"))
        snapshot["objects"] = _klipper_objects()
    return snapshot


def _print_totals() -> dict[str, Any]:
    response = _moonraker_get("/server/history/totals")
    if response["status"] != "available":
        return response
    raw_totals = _fields(response["data"].get("job_totals"), TOTALS)
    totals = {TOTALS[name]: value for name, value in raw_totals.items()
              if type(value) in (int, float) and value >= 0}
    if not totals:
        return {"status": "unavailable", "reason": "history_totals_missing"}
    return {"status": "available", "data": totals}


def collect_printer_data(section: str, model: Optional[str] = None) -> dict[str, Any]:
    sources = {"system": _system_snapshot, "printer": _printer_snapshot, "statistics": _print_totals}
    return {
        "format": "x4-manager-printer-data-v1",
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "printer_model_manually_confirmed": model,
        **{name: sources[name]() for name in (SECTIONS if section == "all" else (section,))},
    }
