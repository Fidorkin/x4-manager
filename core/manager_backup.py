#!/usr/bin/env python3
"""Plan or explicitly create an X4 Manager-only backup."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Optional

from adapters.linux.debian_family import DebianFamilyAdapter
from ownership_manifest import (
    ALLOWED_DIRECTORY_ROOTS,
    ALLOWED_FILES,
    BACKUP_ROOT,
    MANIFEST_PATH,
    REQUIRED_PATHS,
    load_ownership_manifest,
)


MANAGER_UNIT = "x4-manager.service"
BACKUP_FORMAT = 1
SPACE_RESERVE_BYTES = 64 * 1024 * 1024


class BackupError(RuntimeError):
    pass


def backup_plan(manifest: dict[str, Any]) -> dict[str, Any]:
    """Describe the approved Manager-only source scope without writing files."""
    entries = manifest.get("owned_paths", [])
    return {
        "state": "scope_validated" if (
            manifest.get("state") == "validated"
            and manifest.get("scope_verified") is True
        ) else "blocked",
        "backup_root": str(BACKUP_ROOT),
        "installation_id": manifest.get("installation_id"),
        "requires_root": True,
        "requires_manager_service_inactive": True,
        "paths": [dict(entry) for entry in entries],
        "reason": manifest.get("reason"),
        "writes_performed": False,
    }


def _validate_manifest_for_backup(manifest_path: Path) -> dict[str, Any]:
    manifest = load_ownership_manifest(manifest_path)
    if manifest.get("state") != "validated" or manifest.get("scope_verified") is not True:
        raise BackupError("A complete, validated Manager ownership manifest is required for backup.")
    records = manifest.get("owned_paths", [])
    paths = {entry.get("path"): entry for entry in records if isinstance(entry, dict)}
    for required_path, required_kind in REQUIRED_PATHS.items():
        entry = paths.get(required_path)
        if not entry or entry.get("kind") != required_kind or entry.get("state") != "present":
            raise BackupError("A required Manager path is missing or does not match the manifest.")
    return manifest


def _manager_service_is_stopped() -> bool:
    state = DebianFamilyAdapter().read_service_state(MANAGER_UNIT)
    return (
        state.get("observation") == "read_only_query"
        and state.get("load_state") not in (None, "not-found")
        and state.get("active_state") == "inactive"
    )


def _prepare_backup_root() -> None:
    if BACKUP_ROOT != Path("/var/backups/x4-manager"):
        raise BackupError("Configured backup location is outside the approved backup root.")
    for path, mode in ((Path("/var"), None), (Path("/var/backups"), 0o755), (BACKUP_ROOT, 0o700)):
        try:
            item = path.lstat()
        except FileNotFoundError:
            if mode is None:
                raise BackupError("The /var directory is missing.")
            try:
                path.mkdir(mode=mode)
            except OSError as error:
                raise BackupError(f"Cannot create backup directory: {path}") from error
            item = path.lstat()
        except OSError as error:
            raise BackupError(f"Cannot inspect backup directory: {path}") from error
        if (not stat.S_ISDIR(item.st_mode) or stat.S_ISLNK(item.st_mode)
                or item.st_uid != 0 or item.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
                or (path == BACKUP_ROOT and not item.st_mode & stat.S_IWUSR)):
            raise BackupError(f"Backup directory is not a protected root-owned directory: {path}")


def _source_paths(manifest: dict[str, Any]) -> list[Path]:
    records = manifest.get("owned_paths", [])
    declared = {entry.get("path") for entry in records if isinstance(entry, dict)}
    sources: list[Path] = []
    for root in ALLOWED_DIRECTORY_ROOTS:
        if root not in declared:
            raise BackupError(f"Required Manager directory is not declared: {root}")
        sources.append(Path(root))
    for file_path in sorted(ALLOWED_FILES):
        if file_path in declared:
            sources.append(Path(file_path))
    return sources


def _scan_sources(sources: list[Path]) -> tuple[int, int]:
    total_bytes = 0
    entry_count = 0
    for source in sources:
        try:
            metadata = source.lstat()
        except OSError as error:
            raise BackupError(f"Manager path changed or became inaccessible: {source}") from error
        if stat.S_ISLNK(metadata.st_mode):
            raise BackupError(f"Symlinks are not allowed in a Manager backup source: {source}")
        if stat.S_ISREG(metadata.st_mode):
            total_bytes += metadata.st_size
            entry_count += 1
            continue
        if not stat.S_ISDIR(metadata.st_mode):
            raise BackupError(f"Unsupported Manager backup source type: {source}")
        if metadata.st_dev != source.parent.stat().st_dev:
            raise BackupError(f"A mounted filesystem at a Manager root must be diagnosed before backup: {source}")
        root_device = metadata.st_dev
        for current_root, dirnames, filenames in os.walk(str(source), followlinks=False):
            current = Path(current_root)
            for name in list(dirnames):
                child = current / name
                child_info = child.lstat()
                if child_info.st_dev != root_device:
                    raise BackupError(f"A mounted filesystem inside Manager paths must not be copied: {child}")
                if stat.S_ISLNK(child_info.st_mode):
                    dirnames.remove(name)
                    entry_count += 1
                    continue
                if not stat.S_ISDIR(child_info.st_mode):
                    raise BackupError(f"Unsupported entry in Manager data: {child}")
            for name in filenames:
                child = current / name
                child_info = child.lstat()
                if child_info.st_dev != root_device:
                    raise BackupError(f"A mounted filesystem inside Manager paths must not be copied: {child}")
                if stat.S_ISLNK(child_info.st_mode):
                    entry_count += 1
                    continue
                if not stat.S_ISREG(child_info.st_mode):
                    raise BackupError(f"Unsupported file type in Manager data: {child}")
                total_bytes += child_info.st_size
                entry_count += 1
    return total_bytes, entry_count


def _safe_archive_filter(info: tarfile.TarInfo) -> tarfile.TarInfo:
    path = PurePosixPath(info.name)
    if path.is_absolute() or ".." in path.parts or not info.name.startswith("manager-files/"):
        raise BackupError("Archive member path escaped the Manager backup namespace.")
    if not (info.isdir() or info.isreg() or info.issym()):
        raise BackupError("Only regular files, directories, and symbolic links can be backed up.")
    if info.mode & 0o7000:
        raise BackupError("Setuid, setgid, or sticky entries are not allowed in a Manager backup.")
    return info


def _add_metadata(archive: tarfile.TarFile, metadata: dict[str, Any]) -> None:
    import io

    content = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    info = tarfile.TarInfo("BACKUP-INFO.json")
    info.size = len(content)
    info.mode = 0o600
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    info.mtime = int(datetime.now(timezone.utc).timestamp())
    archive.addfile(info, io.BytesIO(content))


def _verify_backup_archive(path: Path, expected_entry_count: int,
                           installation_id: str) -> None:
    seen: set[str] = set()
    source_entries = 0
    metadata_content: Optional[bytes] = None
    try:
        with tarfile.open(str(path), mode="r:gz") as archive:
            for member in archive:
                raw_name = member.name
                normalized_name = raw_name[:-1] if member.isdir() and raw_name.endswith("/") else raw_name
                member_path = PurePosixPath(normalized_name)
                if (member_path.is_absolute() or ".." in member_path.parts
                        or member_path.as_posix() != normalized_name
                        or normalized_name in seen):
                    raise BackupError("Generated backup contains an unsafe or duplicate member path.")
                seen.add(normalized_name)
                if not (member.isdir() or member.isreg() or member.issym()) or member.mode & 0o7000:
                    raise BackupError("Generated backup contains an unsupported file type.")
                if member.isdir():
                    if not normalized_name.startswith("manager-files/"):
                        raise BackupError("Generated backup directory is outside Manager files.")
                    continue
                if member.issym():
                    if not normalized_name.startswith("manager-files/"):
                        raise BackupError("Generated backup link is outside Manager files.")
                    source_entries += 1
                    continue
                handle = archive.extractfile(member)
                if handle is None:
                    raise BackupError("Generated backup contains an unreadable file.")
                count = 0
                content = bytearray() if normalized_name == "BACKUP-INFO.json" else None
                while True:
                    block = handle.read(64 * 1024)
                    if not block:
                        break
                    count += len(block)
                    if content is not None:
                        if len(content) + len(block) > 1024 * 1024:
                            raise BackupError("Generated backup metadata exceeds its size limit.")
                        content.extend(block)
                if count != member.size:
                    raise BackupError("Generated backup contains a truncated file.")
                if normalized_name == "BACKUP-INFO.json":
                    metadata_content = bytes(content or b"")
                elif normalized_name.startswith("manager-files/"):
                    source_entries += 1
                else:
                    raise BackupError("Generated backup file is outside Manager files.")
    except (OSError, EOFError, tarfile.TarError) as error:
        raise BackupError("Generated backup archive could not be read back.") from error

    if source_entries != expected_entry_count or metadata_content is None:
        raise BackupError("Generated backup archive is incomplete.")
    try:
        metadata = json.loads(metadata_content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BackupError("Generated backup metadata is invalid.") from error
    if (not isinstance(metadata, dict)
            or metadata.get("backup_format") != BACKUP_FORMAT
            or metadata.get("manager_id") != "x4-manager"
            or metadata.get("installation_id") != installation_id
            or metadata.get("source_entry_count") != expected_entry_count
            or metadata.get("automatic_restore") is not False
            or metadata.get("includes_linux_or_emmc_images") is not False
            or metadata.get("symbolic_links_followed") is not False):
        raise BackupError("Generated backup metadata does not match the requested installation.")


def _fsync_directory(directory: Path) -> None:
    descriptor = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _unlink_if_present(path: Optional[Path]) -> None:
    if path is None:
        return
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def create_backup(manifest_path: Path = MANIFEST_PATH) -> dict[str, Any]:
    """Create a protected archive of Manager-owned paths; never stop services."""
    if os.geteuid() != 0:
        raise BackupError("Creating a root-owned Manager backup requires root privileges.")
    manifest = _validate_manifest_for_backup(manifest_path)
    if not _manager_service_is_stopped():
        raise BackupError("Stop x4-manager.service through the confirmed installer flow before creating a backup.")
    sources = _source_paths(manifest)
    _prepare_backup_root()
    total_bytes, entry_count = _scan_sources(sources)
    free_bytes = shutil.disk_usage(str(BACKUP_ROOT)).free
    if free_bytes < total_bytes + SPACE_RESERVE_BYTES:
        raise BackupError("Insufficient free space in the Manager backup location.")
    fresh_manifest = _validate_manifest_for_backup(manifest_path)
    if (fresh_manifest.get("installation_id") != manifest.get("installation_id")
            or fresh_manifest.get("owned_paths") != manifest.get("owned_paths")):
        raise BackupError("Manager ownership changed during backup preflight; nothing was written.")
    manifest = fresh_manifest
    if not _manager_service_is_stopped():
        raise BackupError("x4-manager.service is no longer inactive; backup was not started.")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem = f"x4-manager-{timestamp}-{manifest['installation_id']}"
    fd, temporary_name = tempfile.mkstemp(prefix=".x4-manager-backup-", suffix=".tmp", dir=str(BACKUP_ROOT))
    temporary_path = Path(temporary_name)
    archive_path: Optional[Path] = None
    sidecar_tmp: Optional[Path] = None
    os.fchmod(fd, 0o600)
    try:
        with os.fdopen(fd, "wb") as raw_output:
            with tarfile.open(fileobj=raw_output, mode="w:gz") as archive:
                for source in sources:
                    arcname = "manager-files" + source.as_posix()
                    archive.add(str(source), arcname=arcname, recursive=True, filter=_safe_archive_filter)
                _add_metadata(archive, {
                    "backup_format": BACKUP_FORMAT,
                    "manager_id": "x4-manager",
                    "installation_id": manifest["installation_id"],
                    "created_utc": datetime.now(timezone.utc).isoformat(),
                    "ownership_manifest": str(manifest_path),
                    "sources": [str(source) for source in sources],
                    "source_entry_count": entry_count,
                    "uncompressed_bytes": total_bytes,
                    "automatic_restore": False,
                    "includes_linux_or_emmc_images": False,
                    "symbolic_links_followed": False,
                })
            raw_output.flush()
            os.fsync(raw_output.fileno())

        _verify_backup_archive(temporary_path, entry_count, manifest["installation_id"])
        digest = hashlib.sha256(temporary_path.read_bytes()).hexdigest()
        sequence = 0
        while True:
            suffix = f"-{sequence:02d}" if sequence else ""
            archive_path = BACKUP_ROOT / f"{stem}{suffix}.tar.gz"
            try:
                os.link(str(temporary_path), str(archive_path))
                break
            except FileExistsError:
                sequence += 1
        temporary_path.unlink()

        sidecar_path = archive_path.with_name(archive_path.name + ".sha256")
        try:
            sidecar_fd, sidecar_tmp_name = tempfile.mkstemp(prefix=".x4-manager-sha256-", suffix=".tmp", dir=str(BACKUP_ROOT))
            sidecar_tmp = Path(sidecar_tmp_name)
            os.fchmod(sidecar_fd, 0o600)
            with os.fdopen(sidecar_fd, "w", encoding="ascii") as sidecar:
                sidecar.write(f"{digest}  {archive_path.name}\n")
                sidecar.flush()
                os.fsync(sidecar.fileno())
            os.link(str(sidecar_tmp), str(sidecar_path))
        except BaseException:
            _unlink_if_present(sidecar_tmp)
            _unlink_if_present(archive_path)
            raise
        _unlink_if_present(sidecar_tmp)
        _fsync_directory(BACKUP_ROOT)
        return {
            "state": "backup_created",
            "path": str(archive_path),
            "sha256": digest,
            "installation_id": manifest["installation_id"],
            "source_paths": [str(source) for source in sources],
            "source_entry_count": entry_count,
            "uncompressed_bytes": total_bytes,
            "automatic_restore": False,
        }
    except BaseException:
        try:
            _unlink_if_present(temporary_path)
        except OSError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", help="create a backup; default is read-only planning")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH, help="ownership manifest to inspect")
    args = parser.parse_args()
    try:
        manifest = load_ownership_manifest(args.manifest)
        result = create_backup(args.manifest) if args.create else backup_plan(manifest)
    except (OSError, BackupError, tarfile.TarError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Backup plan: {result['state']}")
        print(f"Destination: {result.get('backup_root') or result.get('path')}")
        for entry in result.get("paths", []):
            print(f"Path: {entry['path']} ({entry['kind']}, {entry['state']})")
        if result.get("sha256"):
            print(f"SHA-256: {result['sha256']}")
        print(f"Writes performed: {'yes' if result.get('state') == 'backup_created' else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
