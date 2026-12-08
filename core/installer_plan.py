"""Read-only descriptions of the future universal installer modes."""

from __future__ import annotations

from typing import Any


MODE_PLANS: dict[str, dict[str, Any]] = {
    "clean_install": {
        "purpose": "Install the core and all modules/extensions selected for this release on a printer with no existing Manager installation.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck the confirmed printer model, Linux release, architecture, compatibility evidence, package, and standard Manager locations."},
            {"id": "confirm_clean_target", "effect": "confirmation", "summary": "Require explicit confirmation that no existing Manager installation is present outside the locations this installer can inspect."},
            {"id": "stage_package", "effect": "filesystem_write", "summary": "Stage the complete offline Manager release and validate its checksums before activation."},
            {"id": "activate_manager", "effect": "service_change", "summary": "Install and activate only the Manager-owned application files and service."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the Manager service and local health endpoint respond."},
        ],
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": False,
    },
    "update": {
        "purpose": "Update an installed, responding Manager to a compatible release.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck Manager health, confirmed model, Linux release, compatibility evidence, release contents, and module dependencies."},
            {"id": "backup", "effect": "filesystem_write", "summary": "Create a Manager backup outside the Manager-owned paths before updating."},
            {"id": "stage_update", "effect": "filesystem_write", "summary": "Stage and validate the release before replacing active Manager files."},
            {"id": "activate_update", "effect": "service_change", "summary": "Apply the compatible Manager release and restart only the Manager service if required."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the Manager service and local health endpoint respond."},
        ],
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": True,
    },
    "core_recovery": {
        "purpose": "Repair an existing Manager by replacing only its core while preserving installed modules, extensions, and Manager data.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Confirm the recognized Manager path and service, printer model, Linux release, compatibility evidence, and recovery package."},
            {"id": "backup", "effect": "filesystem_write", "summary": "Create a backup outside the Manager-owned paths before replacing the core."},
            {"id": "stage_core", "effect": "filesystem_write", "summary": "Stage and validate the core files without replacing modules, extensions, or Manager data."},
            {"id": "replace_core", "effect": "filesystem_write", "summary": "Replace only Manager core files and restart only the Manager service."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the Manager service and local health endpoint respond."},
        ],
        "preserves": ["Manager settings", "modules", "extensions", "Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": True,
    },
    "full_reinstall": {
        "purpose": "Back up Manager data, remove the recognized Manager installation completely, and install the selected release from scratch.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck the Manager-owned manifest, target model and Linux release, compatibility evidence, and full offline release."},
            {"id": "backup", "effect": "filesystem_write", "summary": "Create and verify a backup outside the Manager-owned paths before removing anything."},
            {"id": "remove_manager", "effect": "destructive_filesystem_and_service_change", "summary": "Stop the Manager service and remove only the recognized Manager-owned files and service."},
            {"id": "install_fresh", "effect": "filesystem_and_service_change", "summary": "Install the core and all modules/extensions selected for this release as a fresh Manager instance."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the fresh Manager service and local health endpoint respond; retain the backup without restoring it automatically."},
        ],
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": True,
    },
    "remove": {
        "purpose": "Remove only the recognized Manager installation without changing printer or Linux operation.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck the recognized Manager installation and validated ownership manifest; unknown or partial state must stop for manual diagnosis."},
            {"id": "offer_backup", "effect": "confirmation", "summary": "Offer a backup outside the Manager-owned paths by default and require an explicit choice to keep or skip it."},
            {"id": "confirm_removal", "effect": "confirmation", "summary": "Require explicit final confirmation after showing the exact Manager-owned scope to be removed."},
            {"id": "remove_manager", "effect": "destructive_filesystem_and_service_change", "summary": "Stop and remove only the Manager-owned service and files, then verify their removal."},
        ],
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": False,
    },
}


def plans_for_modes(candidate_modes: list[str],
                    ownership_manifest: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Return inert plan descriptions for only the modes currently suggested."""
    ownership_manifest = ownership_manifest or {}
    plans: dict[str, dict[str, Any]] = {}
    for mode in candidate_modes:
        if mode not in MODE_PLANS:
            continue
        plan = dict(MODE_PLANS[mode])
        plan["steps"] = [dict(step) for step in MODE_PLANS[mode]["steps"]]
        if mode in {"full_reinstall", "remove"}:
            plan["backup_root"] = "/var/backups/x4-manager"
            plan["owned_scope"] = {
                "verified": ownership_manifest.get("scope_verified") is True,
                "installation_id": ownership_manifest.get("installation_id"),
                "paths": [dict(item) for item in ownership_manifest.get("owned_paths", [])],
            }
        plans[mode] = plan
    return plans
