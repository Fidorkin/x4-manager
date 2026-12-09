"""Validate the human confirmations required for an unverified test install.

This module is a read-only gate. It does not stage files or activate services.
"""

from __future__ import annotations

import re
from typing import Any, Optional


TOKEN_PART_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,31}$")
CONFIRMATION_ONLY_REQUIREMENTS = {
    "confirm_linux_release",
    "confirm_architecture",
    "confirm_install_target",
    "confirm_no_existing_manager_installation",
    "explicit_confirmation",
    "accept_unverified_compatibility",
}
REQUIRED_CONFIRMATION_REQUIREMENTS = {
    "confirm_linux_release",
    "confirm_architecture",
    "confirm_install_target",
    "confirm_no_existing_manager_installation",
    "explicit_confirmation",
    "accept_unverified_compatibility",
}


def confirmation_token(printer_model: str, os_id: str, os_version_id: str,
                       linux_base_release: str, architecture: str) -> Optional[str]:
    """Return the exact typed phrase for the currently observed target tuple."""
    values = (printer_model, "OS-" + os_id, "VERSION-" + os_version_id,
              "DEBIAN-BASE-" + linux_base_release, architecture)
    normalized = [value.upper().replace(" ", "-") for value in values]
    if any(not TOKEN_PART_PATTERN.fullmatch(value) for value in normalized):
        return None
    return "INSTALL CLEAN HOST TEST {} {} {} {} {} UNVERIFIED".format(*normalized)


def evaluate_test_install_confirmations(
        report: dict[str, Any],
        confirmed_model: str,
        confirmed_linux_release: str,
        confirmed_architecture: str,
        accept_unverified_risk: bool,
        typed_confirmation: str) -> dict[str, Any]:
    """Check every test-install precondition without changing the host.

    The accepted Linux value must exactly match the report's OS ID, OS version,
    and normalized Debian base release. Architecture and model must also match
    the report. Execution remains disabled.
    """
    reasons: list[str] = []
    system = report.get("system") if isinstance(report, dict) else None
    printer = report.get("printer_model") if isinstance(report, dict) else None
    compatibility = report.get("compatibility_preview") if isinstance(report, dict) else None
    manager = report.get("manager") if isinstance(report, dict) else None
    preview = report.get("installer_preview") if isinstance(report, dict) else None

    if not all(isinstance(item, dict) for item in (system, printer, compatibility, manager, preview)):
        return _blocked(["diagnostic_report_incomplete"])

    model = printer.get("value")
    linux = compatibility.get("linux")
    base_release = linux.get("base_release") if isinstance(linux, dict) else None
    os_id = system.get("os_id")
    os_version_id = system.get("os_version_id")
    architecture = system.get("architecture")
    detected_linux = None
    if (isinstance(os_id, str) and os_id
            and isinstance(os_version_id, str) and os_version_id
            and isinstance(base_release, str) and base_release):
        detected_linux = "{} {} (Debian base {})".format(os_id, os_version_id, base_release)
    if (model not in {"x4-pro", "x4-plus"}
            or printer.get("confidence") != "manual_confirmation"
            or confirmed_model != model):
        reasons.append("manual_printer_model_confirmation_missing_or_mismatched")
    if (detected_linux is None
            or confirmed_linux_release != detected_linux):
        reasons.append("linux_release_confirmation_missing_or_mismatched")
    if (not isinstance(architecture, str) or not architecture
            or confirmed_architecture != architecture):
        reasons.append("architecture_confirmation_missing_or_mismatched")
    if accept_unverified_risk is not True:
        reasons.append("unverified_compatibility_risk_not_accepted")

    if manager.get("state") != "no_standard_installation_markers_found":
        reasons.append("host_is_not_in_a_clean_standard_state")
    if compatibility.get("status") != "planned_not_verified":
        reasons.append("target_is_not_an_unverified_planned_combination")
    if compatibility.get("compatibility_verified") is not False:
        reasons.append("test_install_must_not_bypass_or_write_compatibility_evidence")
    candidate_modes = preview.get("candidate_modes")
    if not isinstance(candidate_modes, list) or "test_install" not in candidate_modes:
        reasons.append("test_install_is_not_a_candidate_for_this_host")
    if report.get("mode") != "read_only":
        reasons.append("report_is_not_read_only")

    all_readiness = preview.get("mode_readiness")
    readiness = all_readiness.get("test_install") if isinstance(all_readiness, dict) else None
    if not isinstance(readiness, dict):
        reasons.append("test_install_readiness_is_missing")
    else:
        pending = readiness.get("pending_requirements", [])
        if readiness.get("blocked_requirements"):
            reasons.append("one_or_more_host_readiness_gates_are_blocked")
        if not isinstance(pending, list):
            reasons.append("test_install_pending_requirements_are_invalid")
        elif any(not isinstance(requirement, str) for requirement in pending):
            reasons.append("test_install_pending_requirements_are_invalid")
        else:
            if not REQUIRED_CONFIRMATION_REQUIREMENTS.issubset(set(pending)):
                reasons.append("required_manual_confirmation_gates_are_missing")
            unexpected = sorted(
                requirement for requirement in pending
                if requirement not in CONFIRMATION_ONLY_REQUIREMENTS
            )
            if unexpected:
                reasons.append("non_confirmation_requirements_remain_pending")
        if readiness.get("execution_enabled") is not False:
            reasons.append("test_install_executor_must_remain_disabled_at_confirmation_stage")

    if preview.get("execution_enabled") is not False:
        reasons.append("installer_preview_must_remain_read_only")

    expected_token = None
    if (isinstance(model, str) and isinstance(os_id, str)
            and isinstance(os_version_id, str) and isinstance(base_release, str)
            and isinstance(architecture, str)):
        expected_token = confirmation_token(
            model, os_id, os_version_id, base_release, architecture
        )
    if expected_token is None or typed_confirmation != expected_token:
        reasons.append("typed_target_confirmation_missing_or_mismatched")

    return {
        "state": "confirmations_validated" if not reasons else "blocked",
        "mode": "test_install",
        "target": {
            "printer_model": model,
            "os_id": os_id,
            "os_version_id": os_version_id,
            "debian_base_release": base_release,
            "architecture": architecture,
            "linux_confirmation_label": detected_linux,
            "compatibility_status": compatibility.get("status"),
        },
        "confirmation_token": expected_token,
        "reasons": reasons,
        "execution_enabled": False,
        "compatibility_evidence_written": False,
        "writes_performed": False,
    }


def _blocked(reasons: list[str]) -> dict[str, Any]:
    return {
        "state": "blocked",
        "mode": "test_install",
        "target": None,
        "confirmation_token": None,
        "reasons": reasons,
        "execution_enabled": False,
        "compatibility_evidence_written": False,
        "writes_performed": False,
    }
