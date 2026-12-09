"""Conservative, non-executing installer recommendations."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

from installer_plan import plans_for_modes
from service_unit import (
    assess_systemd_version,
    inspect_dynamic_identity_name,
    inspect_unit,
)


BUILD_INFO_PATH = Path(__file__).with_name("build_info.json")
PYTHON_VERSION_PATTERN = re.compile(r"^(\d+)\.(\d+)$")


def _python_runtime_check() -> dict[str, str]:
    """Compare the current interpreter to the minimum bundled core policy."""
    try:
        build_info = json.loads(BUILD_INFO_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"status": "blocked", "detail": "minimum_python_metadata_unavailable"}
    if not isinstance(build_info, dict):
        return {"status": "blocked", "detail": "minimum_python_metadata_invalid"}
    minimum = build_info.get("minimum_python")
    match = PYTHON_VERSION_PATTERN.fullmatch(minimum) if isinstance(minimum, str) else None
    if match is None:
        return {"status": "blocked", "detail": "minimum_python_metadata_invalid"}
    required = (int(match.group(1)), int(match.group(2)))
    current = (sys.version_info[0], sys.version_info[1])
    return {
        "status": "passed" if current >= required else "blocked",
        "detail": "{}; minimum is {}".format(
            ".".join(str(part) for part in current), minimum
        ),
    }


def _root_privilege_check() -> dict[str, str]:
    """Require root for every mode that may change system-owned paths or services."""
    geteuid = getattr(os, "geteuid", None)
    if not callable(geteuid):
        return {"status": "blocked", "detail": "effective_user_identity_unavailable"}
    try:
        is_root = geteuid() == 0
    except OSError:
        return {"status": "blocked", "detail": "effective_user_identity_unavailable"}
    return {
        "status": "passed" if is_root else "blocked",
        "detail": "running_as_root" if is_root else "root_privileges_required",
    }


def _with_readiness(result: dict[str, Any], manager: dict[str, Any],
                    linux_runtime_adapter: dict[str, Any],
                    printer_model: Optional[str],
                    compatibility_preview: dict[str, Any],
                    adapter_resolution: dict[str, Any],
                    nginx_preflight: dict[str, Any],
                    ownership_manifest: dict[str, Any]) -> dict[str, Any]:
    manager_state = manager.get("state")
    service_unit = inspect_unit()
    systemd_version = assess_systemd_version(linux_runtime_adapter.get("systemd_version"))
    service_identity = inspect_dynamic_identity_name()
    checks = [
        {
            "id": "manager_state",
            "status": "passed" if manager_state in {
                "no_standard_installation_markers_found", "installation_markers_found"
            } else "blocked",
            "detail": manager_state or "unknown",
        },
        {
            "id": "manager_health",
            "status": "passed" if (
                manager_state == "installation_markers_found"
                and manager.get("unit_active_state") == "active"
                and manager.get("api_health", {}).get("state") == "healthy"
            ) else "blocked",
            "detail": "healthy" if (
                manager_state == "installation_markers_found"
                and manager.get("unit_active_state") == "active"
                and manager.get("api_health", {}).get("state") == "healthy"
            ) else "service_or_api_not_healthy",
        },
        {"id": "root_privileges", **_root_privilege_check()},
        {
            "id": "linux_adapter",
            "status": "passed" if linux_runtime_adapter.get("state") == "selected_read_only" else "blocked",
            "detail": linux_runtime_adapter.get("state", "unknown"),
        },
        {
            "id": "nginx_proxy",
            "status": "passed" if nginx_preflight.get("state") == "ready" else "blocked",
            "detail": nginx_preflight.get("state", "unknown"),
        },
        {"id": "python_runtime", **_python_runtime_check()},
        {
            "id": "service_unit",
            "status": "passed" if service_unit.get("state") == "valid_read_only_template" else "blocked",
            "detail": service_unit.get("state", "unknown"),
        },
        {
            "id": "systemd_version",
            "status": "passed" if systemd_version.get("state") == "compatible" else "blocked",
            "detail": "systemd {}; minimum {}".format(
                systemd_version.get("version", "unknown"),
                systemd_version["minimum_version"],
            ),
        },
        {
            "id": "service_identity",
            "status": "passed" if service_identity.get("state") == "available" else "blocked",
            "detail": service_identity.get("reason") or service_identity.get("state", "unknown"),
        },
        {
            "id": "printer_model",
            "status": "passed" if printer_model else "required",
            "detail": printer_model or "manual_confirmation_required",
        },
        {
            "id": "printer_adapter",
            "status": "passed" if adapter_resolution.get("state") == "selected" else "blocked",
            "detail": adapter_resolution.get("state", "unknown"),
        },
        {
            "id": "compatibility_evidence",
            "status": "passed" if compatibility_preview.get("compatibility_verified") else "blocked",
            "detail": compatibility_preview.get("status", "unknown"),
        },
        {
            "id": "ownership_scope",
            "status": "passed" if (
                ownership_manifest.get("scope_verified") is True
                and ownership_manifest.get("state") == "validated"
            ) else (
                "not_applicable" if manager_state == "no_standard_installation_markers_found"
                and ownership_manifest.get("state") == "missing" else "blocked"
            ),
            "detail": ownership_manifest.get("state", "unknown"),
        },
    ]
    result.update({
        "preview_only": True,
        "execution_enabled": False,
        "executable_modes": [],
        "readiness_checks": checks,
        "blocked_by": [check["id"] for check in checks
                       if check["status"] not in {"passed", "not_applicable"}],
        "readiness": "gates_satisfied_for_explicit_installer_confirmation"
        if all(check["status"] in {"passed", "not_applicable"} for check in checks)
        else "blocked",
        "operation_plans": plans_for_modes(
            result.get("candidate_modes", []), ownership_manifest
        ),
    })
    check_by_id = {check["id"]: check for check in checks}
    requirement_checks = {
        "recognized_manager_installation": "manager_state",
        "root_privileges": "root_privileges",
        "healthy_manager": "manager_health",
        "linux_adapter_available": "linux_adapter",
        "verify_linux_adapter": "linux_adapter",
        "nginx_proxy_ready": "nginx_proxy",
        "python_runtime_compatible": "python_runtime",
        "service_unit_template_valid": "service_unit",
        "systemd_version_compatible": "systemd_version",
        "service_identity_available": "service_identity",
        "confirm_printer_model": "printer_model",
        "compatibility_verified": "compatibility_evidence",
        "check_compatibility_evidence": "compatibility_evidence",
        "manager_owned_scope_verified": "ownership_scope",
    }
    mode_readiness = {}
    for mode, requirements in result.get("mode_requirements", {}).items():
        pending = []
        blocked = []
        for requirement in requirements:
            check_id = requirement_checks.get(requirement)
            check = check_by_id.get(check_id) if check_id else None
            if check and check["status"] == "passed":
                continue
            pending.append(requirement)
            if check and check["status"] == "blocked":
                blocked.append(requirement)
        executable_by_cli = mode in {
            "test_install", "core_recovery", "full_reinstall", "remove",
            "printer_stack_check", "printer_stack_recovery",
        }
        mode_readiness[mode] = {
            "status": (
                "blocked" if blocked else
                "confirmation_or_action_required" if pending else
                "ready_for_cli_confirmation" if executable_by_cli else
                "executor_unavailable"
            ),
            "blocked_requirements": blocked,
            "pending_requirements": pending,
            "execution_enabled": False,
        }
    result["mode_readiness"] = mode_readiness
    return result


def plan_operations(manager: dict[str, Any], os_release: dict[str, str],
                    adapter_bundle: dict[str, Any],
                    linux_runtime_adapter: dict[str, Any],
                    printer_model: Optional[str] = None,
                    compatibility_preview: Optional[dict[str, Any]] = None,
                    adapter_resolution: Optional[dict[str, Any]] = None,
                    ownership_manifest: Optional[dict[str, Any]] = None,
                    nginx_preflight: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Return candidate operations; this module never performs them."""
    state = manager.get("state")
    api_health = manager.get("api_health", {}).get("state")
    os_id = (os_release.get("ID") or "").lower()
    version_id = os_release.get("VERSION_ID")
    compatibility_preview = compatibility_preview or {}
    adapter_resolution = adapter_resolution or {}
    ownership_manifest = ownership_manifest or {"state": "missing", "scope_verified": False}
    nginx_preflight = nginx_preflight or {"state": "unknown"}

    def finish(result: dict[str, Any]) -> dict[str, Any]:
        return _with_readiness(
            result, manager, linux_runtime_adapter, printer_model,
            compatibility_preview, adapter_resolution, nginx_preflight, ownership_manifest,
        )

    factory_recovery_supported = (
        printer_model in {"x4-pro", "x4-plus"}
        and str(compatibility_preview.get("linux", {}).get("base_release")) == "10"
        and linux_runtime_adapter.get("state") == "selected_read_only"
        and adapter_resolution.get("selected_adapter_ids")
    )

    def add_stack_check(candidate_modes: list[str], requirements: dict[str, list[str]],
                        notes: dict[str, str]) -> None:
        if not factory_recovery_supported:
            return
        candidate_modes.append("printer_stack_check")
        requirements["printer_stack_check"] = [
            "root_privileges", "confirm_printer_model", "linux_adapter_available",
            "confirm_linux_release", "factory_archive_available", "explicit_confirmation",
        ]
        notes["printer_stack_check"] = (
            "Download and verify the model-matched factory archive, then compare the selected Klipper, Moonraker, "
            "Fluidd, configuration, logs, and G-code files without changing printer files or services."
        )

    def add_stack_recovery(candidate_modes: list[str], requirements: dict[str, list[str]],
                           notes: dict[str, str]) -> None:
        add_stack_check(candidate_modes, requirements, notes)
        if not factory_recovery_supported:
            return
        candidate_modes.append("printer_stack_recovery")
        requirements["printer_stack_recovery"] = [
            "root_privileges", "confirm_printer_model", "linux_adapter_available",
            "confirm_linux_release", "factory_archive_available", "backup_created",
            "explicit_confirmation",
        ]
        notes["printer_stack_recovery"] = (
            "Download and SHA-256 verify the model-matched factory user-space archive, back up /home/mks, "
            "then restore only Klipper, Moonraker, Fluidd, printer configuration, log, and G-code roots. "
            "Linux/eMMC, printer firmware, and files outside those roots are not changed. "
            "Files absent from the factory archive are preserved."
        )

    if adapter_bundle.get("state") != "validated":
        return finish({
            "decision": "diagnostic_only",
            "candidate_modes": [],
            "requires": ["repair_core_package"],
            "reasons": [
                "The bundled adapter catalog is missing or invalid.",
                "Do not install, recover, reinstall, or remove Manager from an incomplete core package.",
            ],
        })

    if linux_runtime_adapter.get("state") != "selected_read_only":
        return finish({
            "decision": "diagnostic_only",
            "candidate_modes": [],
            "requires": ["manual_diagnosis"],
            "reasons": [
                "No implemented offline Linux adapter matches this system, or the Linux identity is uncertain.",
                "Do not install, recover, reinstall, or remove Manager until the Linux environment is identified.",
            ],
        })

    reasons: list[str] = []
    if state in ("possible_partial_installation", "unknown"):
        candidate_modes = []
        mode_requirements: dict[str, list[str]] = {}
        mode_notes: dict[str, str] = {}
        add_stack_check(candidate_modes, mode_requirements, mode_notes)
        return finish({
            "decision": "diagnostic_only",
            "candidate_modes": candidate_modes,
            "mode_requirements": mode_requirements,
            "mode_notes": mode_notes,
            "requires": ["manual_diagnosis"],
            "reasons": manager.get("diagnostic_findings", []) + [
                "No install, repair, reinstall, or removal mode is suggested automatically."
            ],
        })

    service_is_active = manager.get("unit_active_state") == "active"
    manager_is_healthy = api_health == "healthy" and service_is_active

    reasons.append(
        f"Detected {os_id} {version_id}; the offline Linux adapter matches, but printer compatibility still needs evidence."
    )

    reasons.append("Printer model must be explicitly confirmed; host identifiers alone are not proof.")

    if state == "no_standard_installation_markers_found":
        candidate_modes = ["clean_install"]
        mode_requirements = {
            "clean_install": [
                "root_privileges", "confirm_printer_model", "linux_adapter_available",
                "python_runtime_compatible", "service_unit_template_valid",
                "systemd_version_compatible", "service_identity_available",
                "nginx_proxy_ready",
                "compatibility_verified", "confirm_install_target",
                "confirm_no_existing_manager_installation",
            ],
        }
        mode_notes = {
            "clean_install": "Install the release only after its exact printer/Linux combination has verified compatibility evidence.",
        }
        add_stack_recovery(candidate_modes, mode_requirements, mode_notes)
        # A development install is a separate, explicitly unverified path. It is
        # considered only for a manually confirmed printer and an exact target
        # already listed as planned in the compatibility matrix.
        if (printer_model
                and compatibility_preview.get("status") == "planned_not_verified"
                and compatibility_preview.get("architecture")
                # The adapter resolver deliberately withholds executable
                # compatibility status until this target is tested. The
                # development-only install is precisely the gated path for
                # such a planned, unverified target; require that the
                # descriptor selection itself is present and validated.
                and adapter_resolution.get("state") in {
                    "selected", "awaiting_compatibility_evidence"
                }
                and adapter_resolution.get("selected_adapter_ids")):
            candidate_modes.append("test_install")
            mode_requirements["test_install"] = [
                "root_privileges", "confirm_printer_model", "confirm_linux_release",
                "confirm_architecture",
                "linux_adapter_available", "python_runtime_compatible",
                "service_unit_template_valid", "systemd_version_compatible",
                "service_identity_available", "nginx_proxy_ready", "confirm_install_target",
                "confirm_no_existing_manager_installation", "explicit_confirmation",
                "accept_unverified_compatibility",
            ]
            mode_notes["test_install"] = (
                "Development test installation for a manually confirmed model and a planned Linux target. "
                "Require explicit confirmation of the detected Linux release and architecture, and acceptance that compatibility "
                "is unverified. Never record this installation as compatibility evidence or mark the target verified."
            )
        return finish({
            "decision": "clean_install_candidate",
            "candidate_modes": candidate_modes,
            "mode_requirements": mode_requirements,
            "mode_notes": mode_notes,
            "reasons": reasons + [
                "Only the standard Manager path and service were checked; other installation locations were not searched."
            ],
        })

    if state == "installation_markers_found":
        candidate_modes = (
            ["update", "core_recovery", "full_reinstall", "remove"]
            if manager_is_healthy
            else ["core_recovery", "full_reinstall", "remove"]
        )
        mode_requirements = {
                "update": [
                    "root_privileges", "healthy_manager", "linux_adapter_available",
                    "python_runtime_compatible", "service_unit_template_valid",
                    "systemd_version_compatible", "service_identity_available",
                    "confirm_printer_model",
                    "compatibility_verified", "manager_owned_scope_verified",
                    "backup_created",
                    "explicit_confirmation",
                ],
                "core_recovery": [
                    "root_privileges", "recognized_manager_installation", "linux_adapter_available",
                    "python_runtime_compatible", "service_unit_template_valid",
                    "systemd_version_compatible", "service_identity_available",
                    "manager_owned_scope_verified", "backup_created",
                    "confirm_printer_model", "compatibility_verified",
                    "explicit_confirmation",
                ],
                "full_reinstall": [
                    "root_privileges", "linux_adapter_available", "python_runtime_compatible",
                    "service_unit_template_valid", "systemd_version_compatible",
                    "service_identity_available", "backup_created",
                    "manager_owned_scope_verified",
                    "confirm_printer_model", "compatibility_verified",
                    "explicit_confirmation",
                ],
                "remove": [
                    "root_privileges", "recognized_manager_installation", "linux_adapter_available",
                    "backup_offered_or_skipped", "manager_owned_scope_verified",
                    "explicit_confirmation",
                ],
            }
        mode_notes = {
                "update": "Stage and validate the release, stop only X4 Manager, create and verify a backup, replace the Manager release, restart only X4 Manager, and check its local health. A failed activation is left for manual diagnosis; no automatic rollback is performed.",
                "core_recovery": "Replace the core only and preserve Manager settings, modules, and extensions.",
                "full_reinstall": "Create a Manager backup, replace the recognized installation, then install a fresh core with empty Manager data.",
                "remove": "Offer a Manager backup by default and remove only Manager-owned files and services.",
            }
        add_stack_recovery(candidate_modes, mode_requirements, mode_notes)
        return finish({
            "decision": "installed_and_responding" if manager_is_healthy else "installed_but_needs_recovery",
            "candidate_modes": candidate_modes,
            "mode_requirements": mode_requirements,
            "mode_notes": mode_notes,
            "reasons": reasons + ([
                "Manager service is active and its local API responded. Printer and extension health have not been checked."
            ] if manager_is_healthy else [
                "Manager files and service match the known installation, but its service or local API is not healthy. Recovery is a candidate; this preview changes nothing."
            ]),
        })

    return finish({
        "decision": "diagnostic_only",
        "candidate_modes": [],
        "requires": ["manual_diagnosis"],
        "reasons": ["The observed state does not match a known safe installer path."],
    })
