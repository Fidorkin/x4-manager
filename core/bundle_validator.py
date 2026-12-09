#!/usr/bin/env python3
"""Inspect an X4 Manager diagnostic bundle without extracting or executing it."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any, Optional, Tuple


MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_TOTAL_MEMBER_BYTES = 1024 * 1024 * 1024
MAX_MEMBER_BYTES = 128 * 1024 * 1024
MAX_CONTROL_FILE_BYTES = 2 * 1024 * 1024
MAX_MEMBERS = 10000
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
CORE_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
PYTHON_VERSION_PATTERN = re.compile(r"^\d+\.\d+$")
ALLOWED_DIAGNOSTIC_CORE_FILES = {
    "core/api_server.py",
    "core/adapter_registry.py",
    "core/adapter_runtime.py",
    "core/build_info.json",
    "core/bundle_validator.py",
    "core/compatibility.py",
    "core/compatibility_matrix.json",
    "core/host_report.py",
    "core/installer_decision.py",
    "core/installer_plan.py",
    "core/nginx_preflight.py",
    "core/ownership_manifest.py",
    "core/service_unit.py",
    "core/systemd/x4-manager.service",
}
ALLOWED_DIAGNOSTIC_WEB_FILES = {
    "core/web/index.html",
    "core/web/app.css",
    "core/web/app.js",
}
ALLOWED_DIAGNOSTIC_NGINX_FILES = {"core/nginx/x4-manager.conf"}


class BundleValidationError(ValueError):
    """The bundle is malformed, unsafe, or internally inconsistent."""


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BundleValidationError("JSON object contains duplicate keys")
        result[key] = value
    return result


def _safe_relative_path(value: str) -> str:
    if not value or "\\" in value or "\x00" in value or value.startswith("/"):
        raise BundleValidationError("bundle contains an unsafe path")
    if "//" in value:
        raise BundleValidationError("bundle contains a non-canonical path")
    path = PurePosixPath(value)
    if path.as_posix() != value:
        raise BundleValidationError("bundle contains a non-canonical path")
    if any(part in {"", ".", ".."} for part in path.parts):
        raise BundleValidationError("bundle contains a path traversal")
    return path.as_posix()


def _read_member(archive: tarfile.TarFile, member: tarfile.TarInfo) -> Tuple[str, str, Optional[bytes], str]:
    if not (member.isfile() and member.type in {tarfile.REGTYPE, tarfile.AREGTYPE}):
        raise BundleValidationError("bundle may contain regular files only")
    if member.mode & 0o7000:
        raise BundleValidationError("setuid, setgid, or sticky file mode is not allowed")
    if member.size < 0 or member.size > MAX_MEMBER_BYTES:
        raise BundleValidationError("bundle member exceeds the size limit")

    raw_name = _safe_relative_path(member.name)
    components = PurePosixPath(raw_name).parts
    if len(components) < 2:
        raise BundleValidationError("bundle files must be inside one top-level directory")
    root = components[0]
    relative = "/".join(components[1:])
    if not relative:
        raise BundleValidationError("bundle contains an empty member path")

    handle = archive.extractfile(member)
    if handle is None:
        raise BundleValidationError("bundle member could not be read")
    digest = hashlib.sha256()
    control = bytearray() if (
        relative in {"BUNDLE-INFO.json", "SHA256SUMS"} or relative.endswith(".json")
    ) else None
    count = 0
    while True:
        block = handle.read(64 * 1024)
        if not block:
            break
        count += len(block)
        if count > member.size:
            raise BundleValidationError("bundle member exceeds its declared size")
        digest.update(block)
        if control is not None:
            if len(control) + len(block) > MAX_CONTROL_FILE_BYTES:
                raise BundleValidationError("bundle control file exceeds the size limit")
            control.extend(block)
    if count != member.size:
        raise BundleValidationError("bundle member is truncated")
    return root, relative, bytes(control) if control is not None else None, digest.hexdigest()


def _parse_checksums(content: bytes) -> dict[str, str]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise BundleValidationError("SHA256SUMS is not valid UTF-8") from error
    checksums: dict[str, str] = {}
    for line in text.splitlines():
        digest, separator, path = line.partition("  ")
        if not separator or not SHA256_PATTERN.fullmatch(digest):
            raise BundleValidationError("SHA256SUMS contains an invalid entry")
        safe_path = _safe_relative_path(path)
        if safe_path in checksums:
            raise BundleValidationError("SHA256SUMS contains a duplicate path")
        checksums[safe_path] = digest
    if not checksums:
        raise BundleValidationError("SHA256SUMS is empty")
    return checksums


def _parse_info(content: bytes) -> dict[str, Any]:
    try:
        info = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, BundleValidationError) as error:
        raise BundleValidationError("BUNDLE-INFO.json is invalid") from error
    if not isinstance(info, dict):
        raise BundleValidationError("BUNDLE-INFO.json root must be an object")
    if (info.get("bundle_format") != 1
            or info.get("bundle_type") != "read_only_diagnostics"
            or info.get("installation_supported") is not False
            or info.get("offline_adapters_included") is not True
            or info.get("contains_linux_or_emmc_images") is not False):
        raise BundleValidationError("bundle metadata is not a supported read-only diagnostic package")
    source_revision = info.get("source_revision")
    if (not isinstance(info.get("core_version"), str)
            or not isinstance(source_revision, str)
            or (source_revision != "source-tree"
                and not CORE_COMMIT_PATTERN.fullmatch(source_revision))):
        raise BundleValidationError("bundle version or source revision is missing")
    minimum_python = info.get("minimum_python")
    minimum_systemd = info.get("minimum_systemd_version")
    if not isinstance(minimum_python, str) or not PYTHON_VERSION_PATTERN.fullmatch(minimum_python):
        raise BundleValidationError("bundle minimum Python version is missing or invalid")
    if (not isinstance(minimum_systemd, int) or isinstance(minimum_systemd, bool)
            or minimum_systemd < 1):
        raise BundleValidationError("bundle minimum systemd version is missing or invalid")
    included = info.get("included_source_files")
    if not isinstance(included, list) or not included or any(not isinstance(item, str) for item in included):
        raise BundleValidationError("bundle source file list is invalid")
    normalized = [_safe_relative_path(item) for item in included]
    if len(normalized) != len(set(normalized)):
        raise BundleValidationError("bundle source file list contains duplicates")
    return info


def _validate_adapter_catalog(files: dict[str, bytes], checksums: dict[str, str]) -> None:
    required = {
        "core/api_server.py",
        "core/adapter_registry.py",
        "core/adapter_runtime.py",
        "core/host_report.py",
        "core/adapters/manifest.json",
        "core/service_unit.py",
        "core/systemd/x4-manager.service",
    }
    if not required.issubset(checksums):
        raise BundleValidationError("diagnostic bundle is missing required core or adapter files")
    unexpected_core_files = {
        path for path in checksums
        if path.startswith("core/") and path.endswith((".py", ".json", ".service"))
        and path not in ALLOWED_DIAGNOSTIC_CORE_FILES
        and not path.startswith("core/adapters/")
    }
    if unexpected_core_files:
        raise BundleValidationError("diagnostic bundle contains a core component outside the read-only allowlist")
    try:
        manifest = json.loads(
            files["core/adapters/manifest.json"].decode("utf-8"),
            object_pairs_hook=_unique_json_object,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, BundleValidationError) as error:
        raise BundleValidationError("bundled adapter manifest is invalid") from error
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise BundleValidationError("bundled adapter manifest schema is unsupported")
    entries = manifest.get("adapters")
    if not isinstance(entries, list) or not entries:
        raise BundleValidationError("bundled adapter manifest has no adapters")

    seen_ids: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise BundleValidationError("bundled adapter manifest contains an invalid entry")
        adapter_id = entry.get("adapter_id")
        descriptor_path = entry.get("descriptor")
        descriptor_digest = entry.get("sha256")
        if (not isinstance(adapter_id, str) or adapter_id in seen_ids
                or not isinstance(descriptor_path, str)
                or not isinstance(descriptor_digest, str)
                or not SHA256_PATTERN.fullmatch(descriptor_digest)):
            raise BundleValidationError("bundled adapter manifest contains an invalid identity or hash")
        seen_ids.add(adapter_id)
        descriptor_relative = _safe_relative_path("core/adapters/" + descriptor_path)
        descriptor_content = files.get(descriptor_relative)
        if descriptor_content is None or hashlib.sha256(descriptor_content).hexdigest() != descriptor_digest:
            raise BundleValidationError(f"adapter descriptor hash mismatch: {adapter_id}")
        try:
            descriptor = json.loads(
                descriptor_content.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, BundleValidationError) as error:
            raise BundleValidationError(f"adapter descriptor is invalid: {adapter_id}") from error
        if (not isinstance(descriptor, dict)
                or descriptor.get("adapter_id") != adapter_id
                or descriptor.get("kind") != entry.get("kind")):
            raise BundleValidationError(f"adapter descriptor identity mismatch: {adapter_id}")
        if descriptor.get("implementation_state") == "implemented":
            implementation_path = str(PurePosixPath(descriptor_relative).with_name(
                PurePosixPath(descriptor_relative).stem.replace("-", "_") + ".py"
            ))
            if implementation_path not in checksums:
                raise BundleValidationError(f"adapter implementation is missing: {adapter_id}")


def _validate_web_assets(checksums: dict[str, str]) -> None:
    included = {path for path in checksums if path.startswith("core/web/")}
    if included != ALLOWED_DIAGNOSTIC_WEB_FILES:
        raise BundleValidationError("diagnostic bundle must include only the complete approved web shell")


def _validate_nginx_asset(checksums: dict[str, str]) -> None:
    included = {path for path in checksums if path.startswith("core/nginx/")}
    if included != ALLOWED_DIAGNOSTIC_NGINX_FILES:
        raise BundleValidationError("diagnostic bundle must include only the approved LAN proxy template")


def validate_bundle(archive_path: Path) -> dict[str, Any]:
    """Validate file hash, archive layout and contents without writing to disk."""
    archive_path = archive_path.expanduser()
    if archive_path.is_symlink() or not archive_path.is_file():
        raise BundleValidationError("bundle must be a regular file, not a symbolic link")
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise BundleValidationError("compressed bundle exceeds the size limit")

    sidecar_path = archive_path.with_name(archive_path.name + ".sha256")
    if sidecar_path.is_symlink() or not sidecar_path.is_file():
        raise BundleValidationError("bundle SHA-256 sidecar is missing or unsafe")
    sidecar_bytes = sidecar_path.read_bytes()
    if len(sidecar_bytes) > 1024:
        raise BundleValidationError("bundle SHA-256 sidecar is too large")
    try:
        sidecar_line = sidecar_bytes.decode("ascii").strip()
    except UnicodeDecodeError as error:
        raise BundleValidationError("bundle SHA-256 sidecar is not ASCII") from error
    expected_digest, separator, named_file = sidecar_line.partition("  ")
    if (not separator or not SHA256_PATTERN.fullmatch(expected_digest)
            or named_file != archive_path.name):
        raise BundleValidationError("bundle SHA-256 sidecar is malformed or names another file")

    archive_digest = hashlib.sha256()
    with archive_path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            archive_digest.update(block)
    actual_archive_digest = archive_digest.hexdigest()
    if actual_archive_digest != expected_digest:
        raise BundleValidationError("bundle SHA-256 does not match its sidecar")

    expected_root = archive_path.name[:-len(".tar.gz")] if archive_path.name.endswith(".tar.gz") else None
    if not expected_root:
        raise BundleValidationError("bundle filename must end with .tar.gz")

    observed_root: Optional[str] = None
    member_digests: dict[str, str] = {}
    control_files: dict[str, bytes] = {}
    member_count = 0
    total_member_bytes = 0
    try:
        with archive_path.open("rb") as source:
            with tarfile.open(fileobj=source, mode="r|gz") as archive:
                for member in archive:
                    member_count += 1
                    if member_count > MAX_MEMBERS:
                        raise BundleValidationError("bundle contains too many members")
                    root, relative, control, digest = _read_member(archive, member)
                    if root != expected_root or (observed_root is not None and observed_root != root):
                        raise BundleValidationError("bundle must use one top-level directory matching its filename")
                    observed_root = root
                    if relative in member_digests:
                        raise BundleValidationError("bundle contains duplicate member paths")
                    total_member_bytes += member.size
                    if total_member_bytes > MAX_TOTAL_MEMBER_BYTES:
                        raise BundleValidationError("bundle uncompressed size exceeds the limit")
                    member_digests[relative] = digest
                    if control is not None:
                        control_files[relative] = control
    except (OSError, EOFError, tarfile.TarError) as error:
        raise BundleValidationError("bundle archive could not be read") from error

    if "BUNDLE-INFO.json" not in control_files or "SHA256SUMS" not in control_files:
        raise BundleValidationError("bundle metadata or checksum list is missing")
    info = _parse_info(control_files["BUNDLE-INFO.json"])
    build_info_content = control_files.get("core/build_info.json")
    if build_info_content is None:
        raise BundleValidationError("diagnostic bundle is missing core build metadata")
    try:
        build_info = json.loads(
            build_info_content.decode("utf-8"), object_pairs_hook=_unique_json_object
        )
    except (UnicodeDecodeError, json.JSONDecodeError, BundleValidationError) as error:
        raise BundleValidationError("bundled core build metadata is invalid") from error
    if (not isinstance(build_info, dict)
            or build_info.get("minimum_python") != info["minimum_python"]
            or build_info.get("minimum_systemd_version") != info["minimum_systemd_version"]
            or build_info.get("core_version") != info["core_version"]
            or build_info.get("source_commit") != (
                info["source_revision"]
                if CORE_COMMIT_PATTERN.fullmatch(info["source_revision"])
                else None
            )):
        raise BundleValidationError("bundle metadata does not match core build metadata")
    checksums = _parse_checksums(control_files["SHA256SUMS"])
    included = set(info["included_source_files"])
    if included != set(checksums):
        raise BundleValidationError("bundle metadata and SHA256SUMS list different source files")
    if set(member_digests) != included | {"BUNDLE-INFO.json", "SHA256SUMS"}:
        raise BundleValidationError("archive members do not match the declared bundle contents")
    for relative, expected in checksums.items():
        if member_digests.get(relative) != expected:
            raise BundleValidationError(f"SHA-256 mismatch for bundled file: {relative}")
    _validate_adapter_catalog(control_files, checksums)
    _validate_web_assets(checksums)
    _validate_nginx_asset(checksums)
    if not info["source_revision"].startswith(expected_root.rsplit("-", 1)[-1]):
        raise BundleValidationError("bundle filename and source revision do not match")

    return {
        "state": "validated_read_only_bundle",
        "bundle_type": info["bundle_type"],
        "core_version": info["core_version"],
        "source_revision": info["source_revision"],
        "source_file_count": len(included),
        "adapter_files_included": True,
        "installation_supported": False,
        "sha256": actual_archive_digest,
        "writes_performed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="diagnostic .tar.gz and adjacent .sha256 file")
    args = parser.parse_args()
    try:
        report = validate_bundle(args.archive)
    except (OSError, BundleValidationError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
