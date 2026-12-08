#!/usr/bin/env python3
"""Read-only host inventory for the rebuilt X4 Manager installer."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


MANAGER_ROOT = Path("/opt/x4-manager")
MANAGER_UNIT = "x4-manager.service"
OS_RELEASE = Path("/etc/os-release")
DEVICE_TREE_MODEL = Path("/proc/device-tree/model")


def read_os_release(path: Path = OS_RELEASE) -> dict[str, str]:
    """Parse the simple KEY=VALUE format without sourcing shell content."""
    result: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return result

    for line in lines:
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        result[key] = value
    return result


def read_text(path: Path) -> str | None:
    try:
        value = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None
    return value.replace("\x00", "").strip() or None


def read_unit_state() -> dict[str, str | None]:
    """Query systemd metadata only; never starts, stops, or reloads a unit."""
    systemctl = shutil.which("systemctl")
    if not systemctl:
        return {"load_state": None, "active_state": None, "fragment_path": None,
                "observation": "systemctl_not_available"}

    try:
        completed = subprocess.run(
            [systemctl, "show", "--no-pager",
             "--property=LoadState,ActiveState,FragmentPath,WorkingDirectory,ExecStart",
             "--", MANAGER_UNIT],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"load_state": None, "active_state": None, "fragment_path": None,
                "observation": "systemd_query_failed"}

    fields: dict[str, str | None] = {
        "LoadState": None,
        "ActiveState": None,
        "FragmentPath": None,
        "WorkingDirectory": None,
        "ExecStart": None,
    }
    for line in completed.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator and key in fields:
            fields[key] = value or None

    if completed.returncode != 0:
        observation = "systemd_query_failed"
    else:
        observation = "read_only_query"
    return {
        "load_state": fields["LoadState"],
        "active_state": fields["ActiveState"],
        "fragment_path": fields["FragmentPath"],
        "working_directory": fields["WorkingDirectory"],
        "exec_start": fields["ExecStart"],
        "observation": observation,
    }


def manager_presence(root: Path = MANAGER_ROOT,
                     unit: dict[str, str | None] | None = None,
                     health: dict[str, Any] | None = None) -> dict[str, Any]:
    unit = unit if unit is not None else read_unit_state()
    health = health if health is not None else probe_manager_api()
    path_exists = root.exists()
    unit_loaded = unit.get("load_state") not in (None, "not-found")
    unit_matches_path = (
        unit.get("working_directory") == str(root)
        and str(root) in (unit.get("exec_start") or "")
    )

    if path_exists and unit_loaded and unit_matches_path:
        state = "installation_markers_found"
    elif path_exists or unit_loaded or health.get("state") == "healthy":
        state = "possible_partial_installation"
    elif unit.get("observation") == "read_only_query":
        state = "no_standard_installation_markers_found"
    else:
        state = "unknown"

    return {
        "state": state,
        "standard_path_exists": path_exists,
        "unit_load_state": unit.get("load_state"),
        "unit_active_state": unit.get("active_state"),
        "unit_fragment_path": unit.get("fragment_path"),
        "unit_matches_standard_manager_path": unit_matches_path,
        "api_health": health,
        "scope_note": (
            "Only /opt/x4-manager and x4-manager.service were checked; "
            "this does not prove that no installation exists elsewhere."
        ),
    }


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Keep the health probe on loopback if an app returns a redirect."""

    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None


def probe_manager_api() -> dict[str, Any]:
    """Perform a bounded GET to the local status endpoint; never follow redirects."""
    request = urllib.request.Request(
        "http://127.0.0.1:8081/api/system",
        headers={"Accept": "application/json", "Connection": "close"},
        method="GET",
    )
    opener = urllib.request.build_opener(NoRedirectHandler())
    try:
        with opener.open(request, timeout=2) as response:
            if response.status != 200:
                return {"state": "unavailable", "reason": f"http_{response.status}"}
            payload = response.read(64 * 1024 + 1)
    except urllib.error.HTTPError as error:
        return {"state": "unavailable", "reason": f"http_{error.code}"}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {"state": "unavailable", "reason": "connection_failed"}

    if len(payload) > 64 * 1024:
        return {"state": "unavailable", "reason": "response_too_large"}
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"state": "unavailable", "reason": "invalid_json"}
    if not isinstance(data, dict) or not isinstance(data.get("version"), str):
        return {"state": "unavailable", "reason": "unexpected_response"}
    return {"state": "healthy", "version": data["version"]}


def collect_report(model_confirmation: str | None = None) -> dict[str, Any]:
    os_release = read_os_release()
    unit_state = read_unit_state()
    health = probe_manager_api()
    from installer_decision import plan_operations
    from compatibility import assess_target
    from adapter_registry import load_registry
    from adapter_runtime import resolve_adapters

    manager = manager_presence(unit=unit_state, health=health)
    target_compatibility = assess_target(
        model_confirmation, os_release, architecture=platform.machine() or None
    )
    adapter_bundle = load_registry()
    adapter_resolution = resolve_adapters(
        model_confirmation, target_compatibility, adapter_bundle
    )
    plan = plan_operations(manager, os_release, adapter_bundle)
    return {
        "report_schema": 1,
        "mode": "read_only",
        "system": {
            "os_id": os_release.get("ID"),
            "os_name": os_release.get("PRETTY_NAME") or os_release.get("NAME"),
            "os_version_id": os_release.get("VERSION_ID"),
            "os_codename": os_release.get("VERSION_CODENAME"),
            "architecture": platform.machine() or None,
            "kernel": platform.release() or None,
            "python": platform.python_version(),
            "device_tree_model": read_text(DEVICE_TREE_MODEL),
        },
        "printer_model": {
            "value": model_confirmation,
            "confidence": "manual_confirmation" if model_confirmation else "unknown",
            "reason": "Model is supplied manually; host and device-tree identifiers do not prove the physical printer model.",
        },
        "compatibility_preview": target_compatibility,
        "adapter_bundle": adapter_bundle,
        "adapter_resolution": adapter_resolution,
        "manager": manager,
        "installer_preview": plan,
        "limitations": [
            "This report does not assess Linux upgrade compatibility.",
            "This report does not identify physical board revision or screen model.",
            "No files, services, packages, firmware, or printer configuration are changed.",
        ],
    }


def print_human(report: dict[str, Any]) -> None:
    system = report["system"]
    manager = report["manager"]
    print("X4 Manager host report (read-only)")
    print(f"Linux: {system['os_name'] or 'not detected'}")
    print(f"Linux ID/version: {system['os_id'] or '?'} {system['os_version_id'] or ''}".rstrip())
    print(f"Architecture: {system['architecture'] or 'not detected'}")
    print(f"Kernel: {system['kernel'] or 'not detected'}")
    print(f"Device-tree model: {system['device_tree_model'] or 'not available'}")
    model = report["printer_model"]
    if model["value"]:
        print(f"Printer model: {model['value']} (manually confirmed)")
    else:
        print("Printer model: unknown (requires explicit identification)")
    compatibility = report["compatibility_preview"]
    print(f"Compatibility status: {compatibility['status']}")
    if compatibility["reason"]:
        print(f"Compatibility note: {compatibility['reason']}")
    adapter_bundle = report["adapter_bundle"]
    print(f"Offline adapter catalog: {adapter_bundle['state']} ({len(adapter_bundle['bundled_adapters'])} descriptors)")
    if adapter_bundle["state"] == "validated":
        print("Adapter descriptors are bundled; this catalog does not execute adapter code.")
    resolution = report["adapter_resolution"]
    print(f"Adapter selection: {resolution['state']}")
    if resolution["selected_adapter_ids"]:
        print("Selected descriptors: " + ", ".join(resolution["selected_adapter_ids"]))
    if resolution["reason"]:
        print(f"Adapter note: {resolution['reason']}")
    print(f"Manager markers: {manager['state']}")
    if manager["unit_active_state"]:
        print(f"Manager service state: {manager['unit_active_state']}")
    print(f"Manager API: {manager['api_health']['state']}")
    plan = report["installer_preview"]
    print(f"Installer preview: {plan['decision']}")
    if plan["candidate_modes"]:
        print("Candidate modes: " + ", ".join(plan["candidate_modes"]))
    for reason in plan["reasons"]:
        print(f"Note: {reason}")
    print("No system changes were made.")
    if plan["decision"] == "diagnostic_only":
        print("Next step: manual diagnosis; do not run an automatic install or removal.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    parser.add_argument(
        "--confirm-model", choices=("x4-pro", "x4-plus"),
        help="manually confirm the physical printer model for the compatibility preview",
    )
    args = parser.parse_args()
    report = collect_report(model_confirmation=args.confirm_model)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
