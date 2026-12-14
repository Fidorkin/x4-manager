#!/usr/bin/env python3
"""Validate an offline core payload without extracting or executing it."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Optional, Tuple


MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_TOTAL_MEMBER_BYTES = 1024 * 1024 * 1024
MAX_MEMBER_BYTES = 128 * 1024 * 1024
MAX_CONTROL_FILE_BYTES = 2 * 1024 * 1024
MAX_MEMBERS = 10000
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
PYTHON_VERSION_PATTERN = re.compile(r"^\d+\.\d+$")
CORE_SUFFIXES = {".py", ".json", ".service", ".html", ".css", ".js", ".conf", ".md"}
REQUIRED_DOCUMENTS = {
    "README.md",
    "core/README.md",
    "docs/architecture/manager-core-and-installer.md",
}
REQUIRED_CORE_FILES = {
    "core/adapter_registry.py",
    "core/adapter_runtime.py",
    "core/api_server.py",
    "core/build_info.json",
    "core/compatibility.py",
    "core/compatibility_matrix.json",
    "core/core_package_validator.py",
    "core/host_report.py",
    "core/install_preflight.py",
    "core/installer_decision.py",
    "core/installer_lifecycle.py",
    "core/installer_cli.py",
    "core/installer_plan.py",
    "core/manager_backup.py",
    "core/nginx_activation.py",
    "core/nginx_preflight.py",
    "core/ownership_manifest.py",
    "core/ownership_manifest_writer.py",
    "core/printer_stack_recovery.py",
    "core/service_activation.py",
    "core/service_unit.py",
    "core/test_install_confirmation.py",
    "core/test_install_executor.py",
    "core/test_install_cli.py",
    "core/manager_installer_cli.py",
    "core/adapters/manifest.json",
    "core/nginx/x4-manager.conf",
    "core/systemd/x4-manager.service",
    "core/web/app.css",
    "core/web/app.js",
    "core/web/index.html",
}
STAGING_PARENT = Path("/opt")


class PackageValidationError(ValueError):
    """The core package is malformed, unsafe, or internally inconsistent."""


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PackageValidationError("JSON object contains duplicate keys")
        result[key] = value
    return result


def _safe_path(value: str) -> str:
    if not value or "\\" in value or "\x00" in value or value.startswith("/") or "//" in value:
        raise PackageValidationError("package contains an unsafe path")
    path = PurePosixPath(value)
    if path.as_posix() != value or any(part in {"", ".", ".."} for part in path.parts):
        raise PackageValidationError("package contains a non-canonical or traversing path")
    return path.as_posix()


def _read_member(archive: tarfile.TarFile,
                 member: tarfile.TarInfo) -> Tuple[str, str, Optional[bytes], str]:
    if not (member.isfile() and member.type in {tarfile.REGTYPE, tarfile.AREGTYPE}):
        raise PackageValidationError("core package may contain regular files only")
    if member.mode & 0o7000:
        raise PackageValidationError("setuid, setgid, or sticky file mode is not allowed")
    if member.size < 0 or member.size > MAX_MEMBER_BYTES:
        raise PackageValidationError("package member exceeds the size limit")
    raw_name = _safe_path(member.name)
    components = PurePosixPath(raw_name).parts
    if len(components) < 2:
        raise PackageValidationError("package files must be inside one top-level directory")
    root = components[0]
    relative = "/".join(components[1:])
    if not relative:
        raise PackageValidationError("package contains an empty member path")

    handle = archive.extractfile(member)
    if handle is None:
        raise PackageValidationError("package member could not be read")
    digest = hashlib.sha256()
    control = bytearray() if (
        relative in {"CORE-PACKAGE-INFO.json", "SHA256SUMS"} or relative.endswith(".json")
    ) else None
    count = 0
    while True:
        block = handle.read(64 * 1024)
        if not block:
            break
        count += len(block)
        if count > member.size:
            raise PackageValidationError("package member exceeds its declared size")
        digest.update(block)
        if control is not None:
            if len(control) + len(block) > MAX_CONTROL_FILE_BYTES:
                raise PackageValidationError("package control file exceeds the size limit")
            control.extend(block)
    if count != member.size:
        raise PackageValidationError("package member is truncated")
    return root, relative, bytes(control) if control is not None else None, digest.hexdigest()


def _parse_checksums(content: bytes) -> dict[str, str]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise PackageValidationError("SHA256SUMS is not valid UTF-8") from error
    checksums: dict[str, str] = {}
    for line in text.splitlines():
        digest, separator, path = line.partition("  ")
        if not separator or not SHA256_PATTERN.fullmatch(digest):
            raise PackageValidationError("SHA256SUMS contains an invalid entry")
        safe = _safe_path(path)
        if safe in checksums:
            raise PackageValidationError("SHA256SUMS contains a duplicate path")
        checksums[safe] = digest
    if not checksums:
        raise PackageValidationError("SHA256SUMS is empty")
    return checksums


def _load_json(content: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, PackageValidationError) as error:
        raise PackageValidationError("{} is invalid".format(label)) from error
    if not isinstance(value, dict):
        raise PackageValidationError("{} root must be an object".format(label))
    return value


def _validate_metadata(info_content: bytes, files: dict[str, bytes],
                       checksums: dict[str, str], expected_root: str) -> dict[str, Any]:
    info = _load_json(info_content, "CORE-PACKAGE-INFO.json")
    if (info.get("bundle_format") != 1
            or info.get("bundle_type") != "offline_core_payload"
            or info.get("installation_supported") is not False
            or info.get("offline_adapters_included") is not True
            or info.get("contains_linux_or_emmc_images") is not False):
        raise PackageValidationError("core package metadata is unsupported or claims install capability")
    version = info.get("core_version")
    revision = info.get("source_revision")
    minimum_python = info.get("minimum_python")
    minimum_systemd = info.get("minimum_systemd_version")
    if not isinstance(version, str) or not version or not isinstance(revision, str):
        raise PackageValidationError("core package version or source revision is missing")
    if revision != "source-tree" and not COMMIT_PATTERN.fullmatch(revision):
        raise PackageValidationError("core package source revision is malformed")
    if not isinstance(minimum_python, str) or not PYTHON_VERSION_PATTERN.fullmatch(minimum_python):
        raise PackageValidationError("minimum Python version is missing or invalid")
    if (not isinstance(minimum_systemd, int) or isinstance(minimum_systemd, bool)
            or minimum_systemd < 1):
        raise PackageValidationError("minimum systemd version is missing or invalid")

    included = info.get("included_source_files")
    if not isinstance(included, list) or not included or any(not isinstance(item, str) for item in included):
        raise PackageValidationError("core package source file list is invalid")
    normalized = [_safe_path(item) for item in included]
    if len(normalized) != len(set(normalized)) or set(normalized) != set(checksums):
        raise PackageValidationError("package metadata and SHA256SUMS list different source files")
    if not REQUIRED_DOCUMENTS.issubset(checksums):
        raise PackageValidationError("required package documents are missing")
    if not REQUIRED_CORE_FILES.issubset(checksums):
        raise PackageValidationError("core payload is missing one or more required runtime files")
    for path in checksums:
        if path.startswith("core/"):
            if PurePosixPath(path).suffix not in CORE_SUFFIXES:
                raise PackageValidationError("core package contains an unapproved file type")
        elif path not in REQUIRED_DOCUMENTS:
            raise PackageValidationError("package contains a source file outside the core and docs allowlists")
    if "core/build_info.json" not in files:
        raise PackageValidationError("core package build metadata is missing")
    build = _load_json(files["core/build_info.json"], "core/build_info.json")
    expected_commit = revision if COMMIT_PATTERN.fullmatch(revision) else None
    if (build.get("core_version") != version
            or build.get("minimum_python") != minimum_python
            or build.get("minimum_systemd_version") != minimum_systemd
            or build.get("source_commit") != expected_commit):
        raise PackageValidationError("package metadata does not match core build metadata")
    if not expected_root.endswith("-" + revision[:12]):
        raise PackageValidationError("package filename and source revision do not match")
    return info


def _validate_adapters(files: dict[str, bytes], checksums: dict[str, str]) -> None:
    manifest_content = files.get("core/adapters/manifest.json")
    if manifest_content is None:
        raise PackageValidationError("offline adapter manifest is missing")
    manifest = _load_json(manifest_content, "adapter manifest")
    if manifest.get("schema_version") != 1 or manifest.get("adapter_api_version") != 1:
        raise PackageValidationError("adapter manifest schema is unsupported")
    entries = manifest.get("adapters")
    if not isinstance(entries, list) or not entries:
        raise PackageValidationError("adapter manifest has no adapters")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise PackageValidationError("adapter manifest has an invalid entry")
        adapter_id = entry.get("adapter_id")
        descriptor = entry.get("descriptor")
        digest = entry.get("sha256")
        if (not isinstance(adapter_id, str) or adapter_id in seen
                or not isinstance(descriptor, str) or not isinstance(digest, str)
                or not SHA256_PATTERN.fullmatch(digest)):
            raise PackageValidationError("adapter manifest identity or checksum is invalid")
        seen.add(adapter_id)
        descriptor_path = _safe_path("core/adapters/" + descriptor)
        descriptor_content = files.get(descriptor_path)
        if descriptor_content is None or hashlib.sha256(descriptor_content).hexdigest() != digest:
            raise PackageValidationError("adapter descriptor checksum mismatch: {}".format(adapter_id))
        adapter_info = _load_json(descriptor_content, "adapter descriptor")
        if adapter_info.get("adapter_id") != adapter_id or adapter_info.get("kind") != entry.get("kind"):
            raise PackageValidationError("adapter descriptor identity mismatch: {}".format(adapter_id))
        if adapter_info.get("implementation_state") == "implemented":
            descriptor_name = PurePosixPath(descriptor_path).name
            implementation_name = PurePosixPath(descriptor_name).stem.replace("-", "_") + ".py"
            implementation_path = str(PurePosixPath(descriptor_path).with_name(implementation_name))
            if implementation_path not in checksums:
                raise PackageValidationError("adapter implementation is missing: {}".format(adapter_id))


def validate_package(archive_path: Path,
                     include_source_checksums: bool = False) -> dict[str, Any]:
    """Check hashes, metadata, source paths, and adapters without extracting."""
    archive_path = archive_path.expanduser()
    if archive_path.is_symlink() or not archive_path.is_file():
        raise PackageValidationError("core package must be a regular file, not a symbolic link")
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise PackageValidationError("compressed core package exceeds the size limit")
    sidecar_path = archive_path.with_name(archive_path.name + ".sha256")
    if sidecar_path.is_symlink() or not sidecar_path.is_file():
        raise PackageValidationError("package SHA-256 sidecar is missing or unsafe")
    sidecar = sidecar_path.read_bytes()
    if len(sidecar) > 1024:
        raise PackageValidationError("package SHA-256 sidecar is too large")
    try:
        line = sidecar.decode("ascii").strip()
    except UnicodeDecodeError as error:
        raise PackageValidationError("package SHA-256 sidecar is not ASCII") from error
    expected_hash, separator, named_file = line.partition("  ")
    if (not separator or not SHA256_PATTERN.fullmatch(expected_hash)
            or named_file != archive_path.name):
        raise PackageValidationError("package SHA-256 sidecar is malformed")
    actual_hash = hashlib.sha256()
    with archive_path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            actual_hash.update(block)
    if actual_hash.hexdigest() != expected_hash:
        raise PackageValidationError("package SHA-256 does not match its sidecar")

    if not archive_path.name.endswith(".tar.gz"):
        raise PackageValidationError("package filename must end with .tar.gz")
    expected_root = archive_path.name[:-len(".tar.gz")]
    observed_root = None
    members: dict[str, str] = {}
    controls: dict[str, bytes] = {}
    member_count = 0
    total_bytes = 0
    try:
        with archive_path.open("rb") as source:
            with tarfile.open(fileobj=source, mode="r|gz") as archive:
                for member in archive:
                    member_count += 1
                    if member_count > MAX_MEMBERS:
                        raise PackageValidationError("package contains too many members")
                    root, relative, control, digest = _read_member(archive, member)
                    if root != expected_root or (observed_root is not None and observed_root != root):
                        raise PackageValidationError("package must use one top-level directory matching its filename")
                    observed_root = root
                    if relative in members:
                        raise PackageValidationError("package contains duplicate member paths")
                    total_bytes += member.size
                    if total_bytes > MAX_TOTAL_MEMBER_BYTES:
                        raise PackageValidationError("uncompressed package exceeds the size limit")
                    members[relative] = digest
                    if control is not None:
                        controls[relative] = control
    except (OSError, EOFError, tarfile.TarError) as error:
        raise PackageValidationError("core package archive could not be read") from error

    info_content = controls.get("CORE-PACKAGE-INFO.json")
    checksum_content = controls.get("SHA256SUMS")
    if info_content is None or checksum_content is None:
        raise PackageValidationError("package metadata or checksum list is missing")
    checksums = _parse_checksums(checksum_content)
    if set(members) != set(checksums) | {"CORE-PACKAGE-INFO.json", "SHA256SUMS"}:
        raise PackageValidationError("archive members do not match the declared source files")
    for relative, expected in checksums.items():
        if members.get(relative) != expected:
            raise PackageValidationError("SHA-256 mismatch for bundled source: {}".format(relative))

    # Keep only JSON controls plus source bytes needed for build/adapter checks.
    files = {path: content for path, content in controls.items() if path not in {
        "CORE-PACKAGE-INFO.json", "SHA256SUMS"
    }}
    info = _validate_metadata(info_content, files, checksums, expected_root)
    build_info = _load_json(files["core/build_info.json"], "core/build_info.json")
    _validate_adapters(files, checksums)
    result = {
        "state": "validated_core_payload",
        "bundle_type": info["bundle_type"],
        "core_version": info["core_version"],
        "api_version": build_info.get("api_version"),
        "installer_version": build_info.get("installer_version"),
        "minimum_python": info["minimum_python"],
        "minimum_systemd_version": info["minimum_systemd_version"],
        "source_revision": info["source_revision"],
        "source_file_count": len(checksums),
        "offline_adapters_included": True,
        "installation_supported": False,
        "sha256": actual_hash.hexdigest(),
        "writes_performed": False,
    }
    if include_source_checksums:
        result["_source_checksums"] = checksums
    return result


def _protected_directory(path: Path) -> bool:
    if not path.is_absolute():
        return False
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        try:
            metadata = current.lstat()
        except OSError:
            return False
        if (not stat.S_ISDIR(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or metadata.st_uid != 0
                or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
            return False
    return True


def _archive_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def stage_package(archive_path: Path) -> dict[str, Any]:
    """Safely stage a validated payload under /opt without activating it."""
    if os.geteuid() != 0:
        raise PackageValidationError("staging a core payload requires root privileges")
    if not _protected_directory(STAGING_PARENT):
        raise PackageValidationError("/opt is missing or not protected for root-only staging")
    return _stage_package(archive_path, STAGING_PARENT)


def stage_user_package(archive_path: Path, parent: Path) -> dict[str, Any]:
    """Stage in an existing user-owned workspace without elevated privileges."""
    metadata = parent.lstat()
    if (os.geteuid() == 0 or not stat.S_ISDIR(metadata.st_mode)
            or metadata.st_uid != os.geteuid()
            or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
        raise PackageValidationError("User staging requires a protected directory owned by the current user")
    return _stage_package(archive_path, parent)


def _stage_package(archive_path: Path, parent: Path) -> dict[str, Any]:
    validation = validate_package(archive_path, include_source_checksums=True)
    expected_checksums = validation.pop("_source_checksums")
    archive_path = archive_path.expanduser()
    revision = validation["source_revision"]
    initial_archive_digest = validation["sha256"]
    temporary_path = Path(tempfile.mkdtemp(prefix=".x4-manager-stage-", dir=str(parent)))
    directories: set[Path] = {temporary_path}
    extracted: set[str] = set()
    try:
        expected_root = archive_path.name[:-len(".tar.gz")]
        with archive_path.open("rb") as source:
            with tarfile.open(fileobj=source, mode="r|gz") as archive:
                for member in archive:
                    if not (member.isfile() and member.type in {tarfile.REGTYPE, tarfile.AREGTYPE}):
                        raise PackageValidationError("core package may contain regular files only")
                    if member.mode & 0o7000 or member.size < 0 or member.size > MAX_MEMBER_BYTES:
                        raise PackageValidationError("package member has unsafe mode or size")
                    raw_name = _safe_path(member.name)
                    components = PurePosixPath(raw_name).parts
                    if len(components) < 2:
                        raise PackageValidationError("package member is outside its root directory")
                    root = components[0]
                    relative = "/".join(components[1:])
                    if root != expected_root:
                        raise PackageValidationError("package root changed during staging")
                    relative_path = _safe_path(relative)
                    if relative_path in extracted:
                        raise PackageValidationError("package contains a duplicate path during staging")
                    extracted.add(relative_path)
                    target = temporary_path.joinpath(*PurePosixPath(relative_path).parts)
                    current_parent = temporary_path
                    for part in PurePosixPath(relative_path).parts[:-1]:
                        current_parent = current_parent / part
                        if current_parent.exists():
                            info = current_parent.lstat()
                            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                                raise PackageValidationError("staging path contains an unsafe parent")
                        else:
                            current_parent.mkdir(mode=0o755)
                            directories.add(current_parent)

                    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                    flags |= getattr(os, "O_NOFOLLOW", 0)
                    descriptor = os.open(str(target), flags, 0o644)
                    digest = hashlib.sha256()
                    member_source = archive.extractfile(member)
                    if member_source is None:
                        os.close(descriptor)
                        raise PackageValidationError("package member became unreadable during staging")
                    with os.fdopen(descriptor, "wb", closefd=True) as output:
                        os.fchmod(output.fileno(), 0o644)
                        byte_count = 0
                        while True:
                            block = member_source.read(64 * 1024)
                            if not block:
                                break
                            byte_count += len(block)
                            if byte_count > member.size:
                                raise PackageValidationError("package member exceeded its declared size")
                            output.write(block)
                            digest.update(block)
                        output.flush()
                        os.fsync(output.fileno())
                    if byte_count != member.size:
                        raise PackageValidationError("package member was truncated during staging")
                    expected = expected_checksums.get(relative_path)
                    if expected is not None and digest.hexdigest() != expected:
                        raise PackageValidationError("source changed while staging: {}".format(relative_path))

        if extracted != set(expected_checksums) | {"CORE-PACKAGE-INFO.json", "SHA256SUMS"}:
            raise PackageValidationError("staged package file list differs from the validated inventory")
        if _archive_digest(archive_path) != initial_archive_digest:
            raise PackageValidationError("source archive changed while staging")

        for directory in sorted(directories, key=lambda item: len(item.parts), reverse=True):
            os.chmod(str(directory), 0o755)
            descriptor = os.open(str(directory), os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        parent_fd = os.open(str(parent), os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    except BaseException:
        try:
            shutil.rmtree(str(temporary_path))
        except OSError:
            pass
        raise

    return {
        "state": "payload_staged",
        "path": str(temporary_path),
        "core_version": validation["core_version"],
        "source_revision": revision,
        "installation_supported": False,
        "services_changed": False,
        "printer_files_changed": False,
        "writes_performed": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="offline core payload and adjacent .sha256 file")
    parser.add_argument("--stage", action="store_true", help="stage validated files under /opt; does not install or activate them")
    args = parser.parse_args()
    try:
        result = stage_package(args.archive) if args.stage else validate_package(args.archive)
    except (OSError, PackageValidationError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
