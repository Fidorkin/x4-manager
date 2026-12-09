#!/usr/bin/env python3
"""Read-only preflight for an offline X4 Manager core payload and printer host."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from core_package_validator import PackageValidationError, validate_package
from host_report import collect_report


class InstallerSourceMismatchError(ValueError):
    """The installer source does not match the validated core payload."""


def _verify_installer_sources(
        source_checksums: dict[str, str], package: dict[str, Any]) -> None:
    """Require the running installer code to match the validated archive."""
    core_root = Path(__file__).resolve().parent
    for source_path, expected_digest in source_checksums.items():
        if not source_path.startswith("core/") or source_path == "core/build_info.json":
            continue
        relative = Path(source_path).parts[1:]
        local_path = core_root.joinpath(*relative)
        current = core_root
        for part in relative[:-1]:
            current = current / part
            try:
                metadata = current.lstat()
            except OSError as error:
                raise InstallerSourceMismatchError(
                    "Installer source path is missing: {}".format(source_path)
                ) from error
            if not __import__("stat").S_ISDIR(metadata.st_mode) or __import__("stat").S_ISLNK(metadata.st_mode):
                raise InstallerSourceMismatchError(
                    "Installer source path is unsafe: {}".format(source_path)
                )
        try:
            metadata = local_path.lstat()
            if not __import__("stat").S_ISREG(metadata.st_mode) or __import__("stat").S_ISLNK(metadata.st_mode):
                raise InstallerSourceMismatchError(
                    "Installer source file is unsafe: {}".format(source_path)
                )
            actual_digest = hashlib.sha256(local_path.read_bytes()).hexdigest()
        except OSError as error:
            raise InstallerSourceMismatchError(
                "Installer source file is unavailable: {}".format(source_path)
            ) from error
        if actual_digest != expected_digest:
            raise InstallerSourceMismatchError(
                "Installer source differs from the package: {}".format(source_path)
            )

    build_path = core_root / "build_info.json"
    try:
        if build_path.is_symlink() or not build_path.is_file():
            raise InstallerSourceMismatchError("Installer build metadata is missing or unsafe.")
        build = json.loads(build_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InstallerSourceMismatchError("Installer build metadata could not be read.") from error
    if (not isinstance(build, dict)
            or build.get("bundle_format") != 1
            or build.get("core_version") != package.get("core_version")
            or build.get("api_version") != package.get("api_version")
            or build.get("minimum_python") != package.get("minimum_python")
            or build.get("minimum_systemd_version") != package.get("minimum_systemd_version")):
        raise InstallerSourceMismatchError(
            "Installer build metadata does not match the validated package."
        )


CONFIRMATION_ONLY = {
    "confirm_linux_release",
    "confirm_architecture",
    "confirm_install_target",
    "confirm_no_existing_manager_installation",
    "explicit_confirmation",
    "accept_unverified_compatibility",
}


def collect_install_preflight(archive: Path, model: str) -> dict[str, Any]:
    """Validate package and host observations without staging or changing either."""
    package: dict[str, Any]
    try:
        package = validate_package(archive, include_source_checksums=True)
        source_checksums = package.pop("_source_checksums", {})
        _verify_installer_sources(source_checksums, package)
        package_error = None
    except InstallerSourceMismatchError as error:
        package = {"state": "blocked"}
        package_error = str(error)
    except (OSError, PackageValidationError) as error:
        package = {"state": "blocked"}
        package_error = str(error)

    report = collect_report(model_confirmation=model)
    preview = report.get("installer_preview", {})
    readiness_map = preview.get("mode_readiness", {})
    readiness = readiness_map.get("test_install", {}) if isinstance(readiness_map, dict) else {}
    pending = readiness.get("pending_requirements", [])
    blocked = readiness.get("blocked_requirements", [])
    reasons: list[str] = []

    if package.get("state") != "validated_core_payload":
        reasons.append("core_package_invalid")
    if report.get("mode") != "read_only":
        reasons.append("host_report_not_read_only")
    if report.get("manager", {}).get("state") != "no_standard_installation_markers_found":
        reasons.append("host_not_in_clean_standard_state")
    if "test_install" not in preview.get("candidate_modes", []):
        reasons.append("test_install_not_a_candidate")
    if report.get("compatibility_preview", {}).get("status") != "planned_not_verified":
        reasons.append("target_not_listed_as_unverified_planned")
    if report.get("compatibility_preview", {}).get("compatibility_verified") is not False:
        reasons.append("compatibility_state_not_unverified")
    if not isinstance(blocked, list) or blocked:
        reasons.append("host_readiness_blocked")
    if not isinstance(pending, list) or any(item not in CONFIRMATION_ONLY for item in pending):
        reasons.append("non_confirmation_requirements_remain")
    if readiness.get("execution_enabled") is not False:
        reasons.append("installer_preview_must_remain_disabled")

    ready = not reasons
    return {
        "state": "ready_for_manual_confirmation" if ready else "blocked",
        "mode": "test_install",
        "package": {
            key: value for key, value in package.items()
            if not key.startswith("_")
        },
        "package_error": package_error,
        "host": {
            "printer_model": report.get("printer_model"),
            "system": report.get("system"),
            "compatibility": report.get("compatibility_preview"),
            "manager": report.get("manager"),
            "nginx_preflight": report.get("nginx_preflight"),
        },
        "readiness": {
            "status": readiness.get("status"),
            "pending_requirements": pending if isinstance(pending, list) else [],
            "blocked_requirements": blocked if isinstance(blocked, list) else [],
        },
        "reasons": reasons,
        "execution_enabled": False,
        "writes_performed": False,
    }


def _print_human(result: dict[str, Any]) -> None:
    package = result["package"]
    host = result["host"]
    system = host.get("system") or {}
    compatibility = host.get("compatibility") or {}
    print("X4 Manager installation preflight (read-only)")
    print("Result: {}".format(result["state"]))
    print("Package: {} {}".format(package.get("state"), package.get("core_version", "")))
    if result.get("package_error"):
        print("Package issue: {}".format(result["package_error"]))
    print("Printer: {}".format((host.get("printer_model") or {}).get("value") or "not confirmed"))
    print("Linux: {} {} ({})".format(
        system.get("os_id") or "?",
        system.get("os_version_id") or "?",
        system.get("architecture") or "?",
    ))
    print("Compatibility: {}".format(compatibility.get("status") or "unknown"))
    print("Manager state: {}".format((host.get("manager") or {}).get("state") or "unknown"))
    readiness = result["readiness"]
    print("Host readiness: {}".format(readiness.get("status") or "unknown"))
    for reason in result["reasons"]:
        print("Blocked: {}".format(reason))
    for requirement in readiness["blocked_requirements"]:
        print("Host blocker: {}".format(requirement))
    for requirement in readiness["pending_requirements"]:
        print("Still requires confirmation: {}".format(requirement))
    print("No files or services were changed. This payload is not an executable installer.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=("x4-pro", "x4-plus"),
                        help="physical printer model confirmed by the operator")
    parser.add_argument("archive", type=Path,
                        help="offline core payload with adjacent .sha256 file")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()
    try:
        result = collect_install_preflight(args.archive, args.model)
    except Exception as error:
        parser.error("could not collect the read-only installation preflight: {}".format(error))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_human(result)
    return 0 if result["state"] == "ready_for_manual_confirmation" else 2


if __name__ == "__main__":
    raise SystemExit(main())
