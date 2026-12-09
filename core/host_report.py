#!/usr/bin/env python3
"""Read-only host inventory for the rebuilt X4 Manager installer."""

from __future__ import annotations

import argparse
import json
import platform
import re
import stat
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional


MANAGER_ROOT = Path("/opt/x4-manager")
MANAGER_DATA_ROOT = Path("/var/lib/x4-manager")
MANAGER_UNIT = "x4-manager.service"
MANAGER_UNIT_PATH = "/etc/systemd/system/x4-manager.service"
MANAGER_WANTS_LINK = Path("/etc/systemd/system/multi-user.target.wants/x4-manager.service")
OS_RELEASE = Path("/etc/os-release")
DEVICE_TREE_MODEL = Path("/proc/device-tree/model")
BUILD_INFO_PATH = Path(__file__).with_name("build_info.json")
CORE_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


def _observe_path(path: Path) -> dict[str, Optional[str]]:
    """Inspect every path component without following symlinks."""
    if not path.is_absolute():
        return {"state": "unavailable", "kind": "relative_path", "component": str(path)}
    current = Path(path.anchor)
    parts = path.parts[1:]
    for index, part in enumerate(parts):
        current = current / part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            return {"state": "missing", "kind": None, "component": None}
        except OSError:
            return {"state": "unavailable", "kind": None, "component": str(current)}
        is_final = index == len(parts) - 1
        if stat.S_ISLNK(metadata.st_mode):
            return {
                "state": "present",
                "kind": "symlink" if is_final else "symlink_parent",
                "component": str(current),
            }
        if not is_final and not stat.S_ISDIR(metadata.st_mode):
            return {"state": "present", "kind": "non_directory_parent", "component": str(current)}
        if is_final:
            if stat.S_ISDIR(metadata.st_mode):
                kind = "directory"
            elif stat.S_ISREG(metadata.st_mode):
                kind = "file"
            else:
                kind = "other"
            return {"state": "present", "kind": kind, "component": str(current)}
    return {"state": "missing", "kind": None, "component": None}


def _contains_path_token(command: Optional[str], path: Path) -> bool:
    """Match a complete path token in systemd's formatted ExecStart property."""
    if not isinstance(command, str):
        return False
    target = str(path)
    start = 0
    while True:
        index = command.find(target, start)
        if index < 0:
            return False
        end = index + len(target)
        before_ok = index == 0 or command[index - 1] in " \t=:'\"[{"
        after_ok = end == len(command) or command[end] in " \t;}]"
        if before_ok and after_ok:
            return True
        start = index + 1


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


def read_text(path: Path) -> Optional[str]:
    try:
        value = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None
    return value.replace("\x00", "").strip() or None


def read_core_commit(path: Path = BUILD_INFO_PATH) -> Optional[str]:
    """Return the packaged source commit only when build metadata contains a full SHA."""
    try:
        build_info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    commit = build_info.get("source_commit") if isinstance(build_info, dict) else None
    return commit if isinstance(commit, str) and CORE_COMMIT_PATTERN.fullmatch(commit) else None


def manager_presence(root: Path = MANAGER_ROOT,
                     unit: Optional[dict[str, Optional[str]]] = None,
                     health: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    unit = unit if unit is not None else {
        "load_state": None,
        "active_state": None,
        "fragment_path": None,
        "working_directory": None,
        "exec_start": None,
        "observation": "linux_adapter_unavailable",
    }
    health = health if health is not None else probe_manager_api()
    path_observation = _observe_path(root)
    data_path_observation = _observe_path(MANAGER_DATA_ROOT)
    enablement_observation = _observe_path(MANAGER_WANTS_LINK)
    path_exists = path_observation["state"] == "present"
    data_path_exists = data_path_observation["state"] == "present"
    enablement_exists = enablement_observation["state"] == "present"
    enablement_link_valid = enablement_observation["state"] == "missing"
    if enablement_observation.get("kind") == "symlink":
        try:
            enablement_link_valid = (
                os.readlink(str(MANAGER_WANTS_LINK)) == "../x4-manager.service"
            )
        except OSError:
            enablement_link_valid = False
    unit_load_state = unit.get("load_state")
    unit_marker_present = unit_load_state not in (None, "not-found")
    unit_loaded = unit_load_state == "loaded"
    unit_matches_path = (
        unit.get("working_directory") == str(root)
        and unit.get("fragment_path") == MANAGER_UNIT_PATH
        and _contains_path_token(
            unit.get("exec_start"), root / "core" / "api_server.py"
        )
    )

    if (path_observation.get("kind") == "directory" and unit_loaded
            and unit_matches_path and enablement_link_valid):
        state = "installation_markers_found"
    elif (path_exists or data_path_exists or unit_marker_present or enablement_exists
            or health.get("state") == "healthy"):
        state = "possible_partial_installation"
    elif (path_observation["state"] == "unavailable"
            or data_path_observation["state"] == "unavailable"
            or enablement_observation["state"] == "unavailable"):
        state = "unknown"
    elif unit.get("observation") == "read_only_query":
        state = "no_standard_installation_markers_found"
    else:
        state = "unknown"

    findings: list[str] = []
    if state == "installation_markers_found":
        findings.append("The standard Manager directory and service unit point to the same installation.")
    elif state == "possible_partial_installation":
        for label, observation in (("application", path_observation), ("data", data_path_observation)):
            if observation.get("kind") in {"symlink", "symlink_parent"}:
                findings.append("The standard Manager {} path or a parent component is a symlink at {}; its installation scope is ambiguous.".format(label, observation.get("component")))
            elif observation.get("kind") in {"file", "other", "non_directory_parent"}:
                findings.append("The standard Manager {} path or a parent component is not a directory at {}.".format(label, observation.get("component")))
            elif observation.get("state") == "unavailable":
                findings.append("The standard Manager {} path could not be inspected.".format(label))
        if path_exists and not unit_marker_present:
            findings.append("The standard Manager directory exists, but x4-manager.service is not loaded or could not be queried.")
        if data_path_exists and not path_exists and not unit_marker_present:
            findings.append("The Manager data directory exists, but the application directory and service markers are missing.")
        if enablement_exists:
            findings.append("A systemd autostart path for x4-manager.service exists, but the standard Manager installation is not fully recognized or the link target is unexpected.")
        if unit_marker_present and not path_exists:
            findings.append("systemd reports x4-manager.service, but the standard Manager directory is missing.")
        if path_exists and unit_marker_present and not unit_matches_path:
            findings.append("The service unit does not point to the standard Manager directory.")
        if unit_marker_present and not unit_loaded:
            findings.append("systemd reports x4-manager.service as {}; this is not treated as a recognized loaded service.".format(unit_load_state))
        if health.get("state") == "healthy":
            findings.append("The local Manager API responds, but the standard installation markers are incomplete.")
    elif state == "no_standard_installation_markers_found":
        findings.append("No Manager markers were found at the checked standard locations.")
        findings.append("Other paths were not searched, so this does not prove that Manager is absent.")
    else:
        findings.append("The standard Manager state could not be established from the available observations.")

    if unit.get("observation") != "read_only_query":
        findings.append("The systemd service query was unavailable or failed.")
    if health.get("state") != "healthy":
        findings.append("The local Manager API did not return a valid healthy response.")

    return {
        "state": state,
        "diagnostic_findings": findings,
        "standard_path_exists": path_exists,
        "standard_data_path_exists": data_path_exists,
        "standard_path_observation": path_observation,
        "standard_data_path_observation": data_path_observation,
        "systemd_enablement_path_observation": enablement_observation,
        "systemd_enablement_link_valid": enablement_link_valid,
        "unit_load_state": unit.get("load_state"),
        "unit_active_state": unit.get("active_state"),
        "unit_fragment_path": unit.get("fragment_path"),
        "unit_matches_standard_manager_path": unit_matches_path,
        "api_health": health,
        "scope_note": (
            "Only /opt/x4-manager, /var/lib/x4-manager, x4-manager.service, and its multi-user autostart path were checked; "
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
    if (not isinstance(data, dict)
            or data.get("manager_id") != "x4-manager"
            or not isinstance(data.get("version"), str)
            or not data.get("version")
            or not isinstance(data.get("api_version"), str)
            or not data.get("api_version")):
        return {"state": "unavailable", "reason": "unexpected_response"}
    core_commit = data.get("core_commit")
    if (core_commit is not None
            and (not isinstance(core_commit, str)
                 or not CORE_COMMIT_PATTERN.fullmatch(core_commit))):
        return {"state": "unavailable", "reason": "unexpected_response"}
    return {
        "state": "healthy",
        "manager_id": data["manager_id"],
        "version": data["version"],
        "api_version": data["api_version"],
        "core_commit": core_commit,
    }


def collect_report(model_confirmation: Optional[str] = None,
                   health: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    os_release = read_os_release()
    health = probe_manager_api() if health is None else health
    from installer_decision import plan_operations
    from compatibility import assess_target
    from adapter_registry import load_registry
    from adapter_runtime import load_linux_adapter, load_printer_adapter, resolve_adapters
    from ownership_manifest import load_ownership_manifest
    from nginx_preflight import collect_preflight as collect_nginx_preflight

    target_compatibility = assess_target(
        model_confirmation, os_release,
        architecture=platform.machine() or None,
        core_commit=read_core_commit(),
    )
    adapter_bundle = load_registry()
    adapter_resolution = resolve_adapters(
        model_confirmation, target_compatibility, adapter_bundle
    )
    linux_adapter, linux_runtime = load_linux_adapter(os_release, adapter_bundle)
    printer_adapter, printer_runtime = load_printer_adapter(
        model_confirmation, target_compatibility, adapter_bundle
    )
    if linux_adapter is not None:
        unit_state = linux_adapter.read_service_state(MANAGER_UNIT)
        linux_runtime["systemd_version"] = linux_adapter.read_systemd_version()
    else:
        unit_state = {"load_state": None, "active_state": None,
                      "fragment_path": None, "working_directory": None,
                      "exec_start": None, "observation": "linux_adapter_unavailable"}
        linux_runtime["systemd_version"] = {
            "version": None, "observation": "linux_adapter_unavailable"
        }
    if printer_adapter is not None and linux_adapter is not None:
        printer_services = printer_adapter.read_runtime(linux_adapter)
    else:
        printer_services = {}
        if printer_adapter is not None:
            printer_runtime = {
                "state": "linux_runtime_adapter_unavailable",
                "adapter_id": printer_runtime.get("adapter_id"),
            }
    manager = manager_presence(unit=unit_state, health=health)
    ownership_manifest = load_ownership_manifest()
    nginx_preflight = collect_nginx_preflight()
    plan = plan_operations(
        manager, os_release, adapter_bundle, linux_runtime,
        model_confirmation, target_compatibility, adapter_resolution,
        ownership_manifest, nginx_preflight,
    )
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
            "core_commit": read_core_commit(),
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
        "linux_runtime_adapter": linux_runtime,
        "printer_runtime_adapter": printer_runtime,
        "printer_services": printer_services,
        "manager_ownership": ownership_manifest,
        "nginx_preflight": nginx_preflight,
        "manager": manager,
        "installer_preview": plan,
        "limitations": [
            "This report does not assess Linux upgrade compatibility.",
            "This report does not identify physical board revision or screen model.",
            "Read-only Nginx preflight does not run nginx -t; a future installer must validate the staged proxy file before reloading Nginx.",
            "Ownership-manifest validation is a read-only planning check; any future destructive action must recheck paths immediately before use.",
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
    linux_runtime = report["linux_runtime_adapter"]
    print(f"Linux runtime adapter: {linux_runtime['state']}")
    if linux_runtime.get("adapter_id"):
        print(f"Linux adapter ID: {linux_runtime['adapter_id']}")
    systemd = linux_runtime.get("systemd_version", {})
    print("systemd version: {} ({})".format(
        systemd.get("version") if systemd.get("version") is not None else "unknown",
        systemd.get("observation", "unavailable"),
    ))
    nginx_preflight = report.get("nginx_preflight", {})
    print(f"Nginx proxy readiness: {nginx_preflight.get('state', 'unknown')}")
    for reason in nginx_preflight.get("reasons", []):
        print(f"Nginx note: {reason}")
    printer_runtime = report["printer_runtime_adapter"]
    print(f"Printer runtime adapter: {printer_runtime['state']}")
    if printer_runtime.get("adapter_id"):
        print(f"Printer adapter ID: {printer_runtime['adapter_id']}")
    for role, service in report["printer_services"].items():
        print(f"Printer service {role}: load={service['load_state'] or 'unknown'}, active={service['active_state'] or 'unknown'}")
    print(f"Manager markers: {manager['state']}")
    print(f"Standard Manager directory: {'found' if manager['standard_path_exists'] else 'not found'}")
    print(f"Standard Manager data directory: {'found' if manager['standard_data_path_exists'] else 'not found'}")
    print(f"Service unit load state: {manager['unit_load_state'] or 'unknown'}")
    if manager["unit_active_state"]:
        print(f"Manager service state: {manager['unit_active_state']}")
    if manager["unit_fragment_path"]:
        print(f"Service unit file: {manager['unit_fragment_path']}")
    print(f"Service points to standard path: {'yes' if manager['unit_matches_standard_manager_path'] else 'no'}")
    print(f"Manager API: {manager['api_health']['state']}")
    for finding in manager["diagnostic_findings"]:
        print(f"Manager diagnosis: {finding}")
    ownership = report["manager_ownership"]
    print(f"Manager ownership manifest: {ownership['state']}")
    print(f"Manager-owned scope verified: {'yes' if ownership['scope_verified'] else 'no'}")
    if ownership.get("owned_path_count"):
        print(f"Ownership paths present: {ownership['present_path_count']}/{ownership['owned_path_count']}")
    for owned_path in ownership.get("owned_paths", []):
        print(f"Owned Manager path: {owned_path['path']} ({owned_path['kind']}, {owned_path['state']})")
    for path in ownership.get("missing_paths", []):
        print(f"Missing owned path: {path}")
    for path in ownership.get("unsafe_paths", []):
        print(f"Unsafe owned path: {path}")
    if ownership.get("reason"):
        print(f"Ownership note: {ownership['reason']}")
    plan = report["installer_preview"]
    print(f"Installer preview: {plan['decision']}")
    print(f"Operation readiness: {plan['readiness']}")
    root_check = next(
        (check for check in plan.get("readiness_checks", [])
         if check.get("id") == "root_privileges"),
        None,
    )
    if root_check:
        print("Installer privileges: {} ({})".format(
            root_check["status"], root_check["detail"]
        ))
    if plan["candidate_modes"]:
        print("Candidate modes: " + ", ".join(plan["candidate_modes"]))
    for mode, readiness in plan.get("mode_readiness", {}).items():
        print(f"Mode {mode}: {readiness['status']}")
        if readiness["pending_requirements"]:
            print("  Pending: " + ", ".join(readiness["pending_requirements"]))
    for mode, operation_plan in plan.get("operation_plans", {}).items():
        print(f"Planned sequence for {mode} (not executable):")
        scope = operation_plan.get("owned_scope")
        if scope is not None:
            print(f"  Verified Manager-owned scope: {'yes' if scope['verified'] else 'no'}")
        if operation_plan.get("backup_root"):
            print(f"  Backup destination: {operation_plan['backup_root']}")
        for index, step in enumerate(operation_plan["steps"], start=1):
            print(f"  {index}. {step['summary']}")
        if operation_plan.get("failure_handling"):
            print(f"  On failure: {operation_plan['failure_handling']}")
        print("  Preserves: " + ", ".join(operation_plan["preserves"]))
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
