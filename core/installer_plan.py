"""Read-only descriptions of installer operations supported by the CLI."""

from __future__ import annotations

from typing import Any, Optional


MODE_PLANS: dict[str, dict[str, Any]] = {
    "test_install": {
        "purpose": "Install a development build only for a manually confirmed printer/Linux combination that is listed as planned but has not yet been verified.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck that no standard Manager installation is present, confirm the physical printer model, verify that its detected Linux release is listed as planned, record the architecture for manual confirmation, and confirm the existing Nginx service and include path are ready."},
            {"id": "confirm_unverified_target", "effect": "confirmation", "summary": "Show the exact printer model, Linux release, and architecture; require separate explicit confirmation of the model, release, and architecture, plus acceptance that compatibility is unverified."},
            {"id": "stage_package", "effect": "filesystem_write", "summary": "Stage the complete offline development release and validate its checksums before activation."},
            {"id": "activate_test_manager", "effect": "service_change", "summary": "Install the Manager-owned files and systemd unit, start only x4-manager.service, and confirm its local API health. Then add the dedicated Nginx proxy file, validate the full configuration with nginx -t, and reload only Nginx; do not modify printer services, firmware, or configuration."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Check the Manager service and local health endpoint, then show that this was an unverified development installation."},
        ],
        "failure_handling": "If staging or validation fails, do not activate the service. If activation or health checks fail, stop for manual diagnosis; do not alter printer services or automatically claim compatibility.",
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": False,
        "compatibility_evidence_created": False,
    },
    "clean_install": {
        "purpose": "Install the Manager core on a printer with no recognized Manager installation after compatibility is verified.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck the confirmed printer model, Linux release, architecture, compatibility evidence, package, and standard Manager locations."},
            {"id": "confirm_install", "effect": "confirmation", "summary": "Show the target and require explicit confirmation that this is a clean install and no Manager exists outside the locations inspected."},
            {"id": "stage_package", "effect": "filesystem_write", "summary": "Stage the complete offline Manager release and validate its checksums before activation."},
            {"id": "activate_manager", "effect": "service_change", "summary": "Install the Manager core and its unit, start only x4-manager.service, and confirm its local API health. Then add the dedicated Nginx proxy file, validate the full configuration with nginx -t, and reload only Nginx."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the Manager service and local health endpoint respond."},
        ],
        "failure_handling": "If staging or validation fails, do not activate the service; remove only the incomplete staging directory.",
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": False,
    },
    "update": {
        "purpose": "Update an installed, responding Manager to a compatible release.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck Manager health, confirmed model, Linux release, compatibility evidence, release contents, and module dependencies."},
            {"id": "confirm_update", "effect": "confirmation", "summary": "Show the current and target versions and require explicit confirmation."},
            {"id": "stage_update", "effect": "filesystem_write", "summary": "Stage and validate the release before stopping the active Manager."},
            {"id": "stop_manager", "effect": "service_change", "summary": "Stop only x4-manager.service before snapshotting Manager data."},
            {"id": "backup", "effect": "filesystem_write", "summary": "Create and verify a Manager backup outside the Manager-owned paths before updating."},
            {"id": "activate_update", "effect": "service_change", "summary": "Apply the compatible Manager release and restart only the Manager service if required."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the Manager service and local health endpoint respond."},
        ],
        "failure_handling": "If release staging fails, leave the active Manager running. If backup fails after it is stopped, keep the current files and restart the original Manager service.",
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": True,
    },
    "core_recovery": {
        "purpose": "Repair an existing Manager by replacing only its core while preserving installed modules, extensions, and Manager data.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Confirm the recognized Manager path and service, printer model, Linux release, compatibility evidence, and recovery package."},
            {"id": "confirm_recovery", "effect": "confirmation", "summary": "Show the recovery scope and require explicit confirmation."},
            {"id": "stage_core", "effect": "filesystem_write", "summary": "Stage and validate only the core files before stopping the active Manager."},
            {"id": "stop_manager", "effect": "service_change", "summary": "Stop only x4-manager.service before snapshotting Manager data."},
            {"id": "backup", "effect": "filesystem_write", "summary": "Create and verify a backup outside the Manager-owned paths before replacing the core."},
            {"id": "replace_core", "effect": "filesystem_write", "summary": "Replace only Manager core files and start only the Manager service."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the Manager service and local health endpoint respond."},
        ],
        "failure_handling": "If core staging fails, leave the existing Manager running. If backup fails after it is stopped, keep the existing core and restart the original Manager service.",
        "preserves": ["Manager settings", "modules", "extensions", "Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": True,
    },
    "printer_stack_recovery": {
        "purpose": "Restore the model-matched factory Klipper, Moonraker, Fluidd, configuration, logs, and G-code directories while leaving Linux/eMMC and printer firmware alone.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Require a manually confirmed X4 model, Debian base release 10, known printer-service states, no nested mounts under /home/mks, and the pinned model-specific factory archive."},
            {"id": "confirm_factory_restore", "effect": "confirmation", "summary": "Show the exact /home/mks backup scope, restored directories, preserved extra files, and require a typed final confirmation."},
            {"id": "download_and_verify", "effect": "network_read_and_local_write", "summary": "After final confirmation, download the factory user-space archive and verify its fixed size, SHA-256, archive paths, file types, and required Fluidd/Klipper directories."},
            {"id": "stop_printer_services", "effect": "service_change", "summary": "Stop only Klipper and Moonraker before creating a consistent file backup."},
            {"id": "backup_printer_files", "effect": "filesystem_write", "summary": "Create and read back a SHA-256 verified backup of all of /home/mks before replacing files."},
            {"id": "restore_factory_roots", "effect": "filesystem_write", "summary": "Overlay only Klipper, Moonraker, Fluidd, printer_data, Klipper configuration/logs, and G-code roots from the pinned archive; leave extra files and unrelated home directories in place."},
            {"id": "restart_printer_services", "effect": "service_change", "summary": "Restart Klipper and Moonraker and report the verified backup location."},
        ],
        "failure_handling": "If download, validation, backup, or service preflight fails, do not stop services or change printer files. If restore or restart fails, restore the verified /home/mks backup and restart the original Klipper/Moonraker services; retain the backup for manual review.",
        "preserves": ["Linux", "eMMC layout", "printer MCU firmware", "files outside the selected Klipper/Fluidd roots", "files absent from the factory archive", "verified full /home/mks backup"],
        "automatic_backup": True,
        "compatibility_evidence_created": False,
    },
    "printer_stack_check": {
        "purpose": "Compare Klipper, Moonraker, Fluidd, printer configuration, logs, and G-code files with the model-matched factory archive without changing printer files or services.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Require a manually confirmed X4 model, Debian base release 10, readable /home/mks, no nested mounts, and the pinned model-specific factory archive."},
            {"id": "confirm_factory_check", "effect": "confirmation", "summary": "Explain that the archive will be downloaded temporarily and only the selected printer-software trees will be compared."},
            {"id": "download_and_verify", "effect": "network_read_and_temporary_local_write", "summary": "Download the pinned archive, verify its size and SHA-256, and read its selected file contents."},
            {"id": "compare_printer_files", "effect": "read_only", "summary": "Compare factory paths, file contents, types, permissions, and owners with /home/mks; report missing, extra, and different paths."},
            {"id": "report_service_states", "effect": "read_only", "summary": "Read Klipper and Moonraker systemd states and include them in the report."},
            {"id": "remove_temporary_archive", "effect": "temporary_file_cleanup", "summary": "Remove the downloaded archive after comparison; leave printer files and services unchanged."},
        ],
        "failure_handling": "If download or verification fails, report the error and do not touch printer files or services. The temporary archive is removed on exit.",
        "preserves": ["all printer files", "Klipper and Moonraker service states", "Linux", "eMMC layout", "printer MCU firmware"],
        "automatic_backup": False,
        "compatibility_evidence_created": False,
    },
    "full_reinstall": {
        "purpose": "Back up Manager data, remove the recognized Manager installation completely, and install the selected release from scratch.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck the Manager-owned manifest, target model and Linux release, compatibility evidence, and full offline release."},
            {"id": "confirm_full_reinstall", "effect": "confirmation", "summary": "Show the ownership scope and target release, then require explicit confirmation before stopping or changing Manager."},
            {"id": "stage_release", "effect": "filesystem_write", "summary": "Stage and validate the full offline release before stopping or deleting the current Manager."},
            {"id": "stop_manager", "effect": "service_change", "summary": "Stop only x4-manager.service before snapshotting Manager data."},
            {"id": "backup", "effect": "filesystem_write", "summary": "Create and verify a backup outside the Manager-owned paths before removing anything."},
            {"id": "remove_manager", "effect": "destructive_filesystem_and_service_change", "summary": "Remove only the recognized Manager-owned files and service."},
            {"id": "install_fresh", "effect": "filesystem_and_service_change", "summary": "Install a fresh Manager core instance with empty Manager data. Modules and extensions are not included at this stage."},
            {"id": "verify_health", "effect": "read_only_after_change", "summary": "Confirm the fresh Manager service and local health endpoint respond; retain the backup without restoring it automatically."},
        ],
        "failure_handling": "If release staging fails, leave the active Manager running. If backup fails after it is stopped, retain the original installation and restart its service. Never begin removal without a verified backup and staged release. If fresh installation fails after removal, keep the backup and stop for diagnosis; do not restore it automatically.",
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services", "the verified backup"],
        "automatic_backup": True,
    },
    "remove": {
        "purpose": "Remove only the recognized Manager installation without changing printer or Linux operation.",
        "steps": [
            {"id": "preflight", "effect": "read_only", "summary": "Recheck the recognized Manager installation and validated ownership manifest; unknown or partial state must stop for manual diagnosis."},
            {"id": "offer_backup", "effect": "confirmation", "summary": "Offer a backup outside the Manager-owned paths by default and require an explicit choice to keep or skip it."},
            {"id": "confirm_removal", "effect": "confirmation", "summary": "Require explicit final confirmation after showing the exact Manager-owned scope to be removed."},
            {"id": "stop_manager", "effect": "service_change", "summary": "Stop only x4-manager.service."},
            {"id": "backup_if_selected", "effect": "filesystem_write", "summary": "If backup was selected, create and verify it outside the Manager-owned paths before deletion."},
            {"id": "remove_manager", "effect": "destructive_filesystem_and_service_change", "summary": "Remove only the Manager-owned service and files, then verify their removal."},
        ],
        "failure_handling": "If the selected backup cannot be verified, keep Manager files and restart its service. Removal proceeds without a backup only after the user explicitly chose to skip it.",
        "preserves": ["Linux", "Klipper", "Moonraker", "printer firmware", "printer configuration", "screen software", "unrelated services"],
        "automatic_backup": False,
    },
}


def plans_for_modes(candidate_modes: list[str],
                    ownership_manifest: Optional[dict[str, Any]] = None) -> dict[str, dict[str, Any]]:
    """Return inert plan descriptions for only the modes currently suggested."""
    ownership_manifest = ownership_manifest or {}
    plans: dict[str, dict[str, Any]] = {}
    for mode in candidate_modes:
        if mode not in MODE_PLANS:
            continue
        plan = dict(MODE_PLANS[mode])
        plan["steps"] = [dict(step) for step in MODE_PLANS[mode]["steps"]]
        if mode in {"update", "core_recovery", "full_reinstall", "remove"}:
            plan["backup_root"] = "/var/backups/x4-manager"
            plan["owned_scope"] = {
                "verified": ownership_manifest.get("scope_verified") is True,
                "installation_id": ownership_manifest.get("installation_id"),
                "paths": [dict(item) for item in ownership_manifest.get("owned_paths", [])],
            }
        plans[mode] = plan
    return plans
