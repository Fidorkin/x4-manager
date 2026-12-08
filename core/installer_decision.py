"""Conservative, non-executing installer recommendations."""

from __future__ import annotations

from typing import Any


def plan_operations(manager: dict[str, Any], os_release: dict[str, str],
                    adapter_bundle: dict[str, Any]) -> dict[str, Any]:
    """Return candidate operations; this module never performs them."""
    state = manager.get("state")
    api_health = manager.get("api_health", {}).get("state")
    os_id = (os_release.get("ID") or "").lower()
    version_id = os_release.get("VERSION_ID")

    if adapter_bundle.get("state") != "validated":
        return {
            "decision": "diagnostic_only",
            "candidate_modes": [],
            "requires": ["repair_core_package"],
            "reasons": [
                "The bundled adapter catalog is missing or invalid.",
                "Do not install, recover, reinstall, or remove Manager from an incomplete core package.",
            ],
        }

    reasons: list[str] = []
    if state in ("possible_partial_installation", "unknown"):
        return {
            "decision": "diagnostic_only",
            "candidate_modes": [],
            "requires": ["manual_diagnosis"],
            "reasons": [
                "Manager installation state is incomplete or could not be established.",
                "No install, repair, reinstall, or removal action is recommended automatically.",
            ],
        }

    service_is_active = manager.get("unit_active_state") == "active"
    if state == "installation_markers_found" and (
            api_health != "healthy" or not service_is_active):
        return {
            "decision": "diagnostic_only",
            "candidate_modes": [],
            "requires": ["manual_diagnosis"],
            "reasons": [
                "Manager files and service markers exist, but both an active service and a healthy local API response were not confirmed.",
                "Do not replace or remove files until the installed state has been reviewed.",
            ],
        }

    if os_id not in {"debian", "armbian"} or version_id is None:
        reasons.append("Linux distribution or version is not identified in the current compatibility matrix.")
    else:
        reasons.append(
            f"Detected {os_id} {version_id}; compatibility still needs an explicit adapter check."
        )

    reasons.append("Printer model must be explicitly confirmed; host identifiers alone are not proof.")

    if state == "no_standard_installation_markers_found":
        return {
            "decision": "clean_install_candidate",
            "candidate_modes": ["clean_install"],
            "requires": ["confirm_printer_model", "verify_linux_adapter",
                         "check_compatibility_evidence", "confirm_install_target"],
            "reasons": reasons + [
                "Only the standard Manager path and service were checked; other installation locations were not searched."
            ],
        }

    if state == "installation_markers_found" and api_health == "healthy":
        return {
            "decision": "installed_and_responding",
            "candidate_modes": ["update", "core_recovery", "full_reinstall", "remove"],
            "requires": ["confirm_printer_model", "verify_linux_adapter",
                         "check_compatibility_evidence"],
            "mode_notes": {
                "update": "Detailed update sequence remains to be defined.",
                "core_recovery": "Replace the core only and preserve Manager settings, modules, and extensions.",
                "full_reinstall": "Create a Manager backup by default, remove the Manager-owned installation, then install afresh.",
                "remove": "Offer a Manager backup by default and remove only Manager-owned files and services.",
            },
            "reasons": reasons + [
                "Manager responded on its local status endpoint. The installer has not checked printer or extension health."
            ],
        }

    return {
        "decision": "diagnostic_only",
        "candidate_modes": [],
        "requires": ["manual_diagnosis"],
        "reasons": ["The observed state does not match a known safe installer path."],
    }
