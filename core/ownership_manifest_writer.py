#!/usr/bin/env python3
"""Plan or explicitly register the installed X4 Manager ownership scope."""

from __future__ import annotations

import argparse
import json
import os
import stat
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from adapters.linux.debian_family import DebianFamilyAdapter
from ownership_manifest import (
    ALLOWED_SERVICES,
    MANIFEST_PATH,
    REQUIRED_PATHS,
    load_ownership_manifest,
)


MANAGER_UNIT = "x4-manager.service"


def _inspect_owned_path(path: Path, expected_kind: str) -> Dict[str, Any]:
    current = Path(path.anchor)
    parts = path.parts[1:]
    for index, part in enumerate(parts):
        current = current / part
        try:
            item = current.lstat()
        except FileNotFoundError:
            return {"path": str(path), "state": "missing", "reason": "path_not_found"}
        except OSError:
            return {"path": str(path), "state": "unsafe", "reason": "path_not_accessible"}
        if stat.S_ISLNK(item.st_mode):
            return {"path": str(path), "state": "unsafe", "reason": "symlink_component"}
        if item.st_uid != 0 or item.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return {"path": str(path), "state": "unsafe", "reason": "not_protected_root_owned"}
        if index < len(parts) - 1 and not stat.S_ISDIR(item.st_mode):
            return {"path": str(path), "state": "unsafe", "reason": "parent_not_directory"}
    actual_kind = "directory" if stat.S_ISDIR(item.st_mode) else (
        "file" if stat.S_ISREG(item.st_mode) else "other"
    )
    if actual_kind != expected_kind:
        return {"path": str(path), "state": "unsafe", "reason": "wrong_file_type"}
    return {"path": str(path), "state": "present", "kind": actual_kind}


def inspect_installation(manifest_path: Path = MANIFEST_PATH) -> dict[str, Any]:
    """Check whether a complete, protected installation can be registered."""
    owned = [
        _inspect_owned_path(Path(path), kind)
        for path, kind in sorted(REQUIRED_PATHS.items())
    ]
    unit = DebianFamilyAdapter().read_service_state(MANAGER_UNIT)
    manifest_exists = False
    try:
        manifest_path.lstat()
        manifest_exists = True
    except FileNotFoundError:
        pass
    except OSError:
        manifest_exists = True

    blockers = [entry for entry in owned if entry.get("state") != "present"]
    if unit.get("observation") != "read_only_query":
        blockers.append({"path": MANAGER_UNIT, "state": "unsafe", "reason": "service_query_failed"})
    if unit.get("load_state") != "loaded":
        blockers.append({"path": MANAGER_UNIT, "state": "unsafe", "reason": "service_unit_not_loaded"})
    expected_unit_path = "/etc/systemd/system/x4-manager.service"
    if unit.get("load_state") == "loaded" and unit.get("fragment_path") != expected_unit_path:
        blockers.append({"path": MANAGER_UNIT, "state": "unsafe", "reason": "service_unit_path_mismatch"})
    if manifest_exists:
        blockers.append({"path": str(manifest_path), "state": "conflict", "reason": "manifest_already_exists"})

    return {
        "state": "ready" if not blockers else "blocked",
        "requires_root": True,
        "running_as_root": os.geteuid() == 0,
        "manifest_path": str(manifest_path),
        "installation_id": None,
        "owned_paths": owned,
        "service": {
            "unit": MANAGER_UNIT,
            "load_state": unit.get("load_state"),
            "active_state": unit.get("active_state"),
            "fragment_path": unit.get("fragment_path"),
        },
        "blockers": blockers,
        "writes_performed": False,
    }


def _fsync_directory(directory: Path) -> None:
    descriptor = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _unlink_if_matches(path: Path, device: int, inode: int) -> None:
    try:
        current = path.lstat()
    except FileNotFoundError:
        return
    if current.st_dev == device and current.st_ino == inode and stat.S_ISREG(current.st_mode):
        path.unlink()


def write_ownership_manifest(manifest_path: Path = MANIFEST_PATH) -> Dict[str, Any]:
    """Create the ownership manifest once; never overwrite an existing one."""
    if manifest_path != MANIFEST_PATH:
        raise ValueError("The ownership manifest can only be created at its fixed Manager path.")
    if os.geteuid() != 0:
        raise PermissionError("Creating the Manager ownership manifest requires root privileges.")
    plan = inspect_installation(manifest_path)
    if plan["state"] != "ready":
        raise RuntimeError("The installed Manager scope is incomplete or ambiguous; no manifest was written.")

    document = {
        "schema_version": 1,
        "manager_id": "x4-manager",
        "installation_id": uuid.uuid4().hex,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "owned_services": sorted(ALLOWED_SERVICES),
        "owned_paths": [
            {"path": path, "kind": kind}
            for path, kind in sorted(REQUIRED_PATHS.items())
        ],
    }
    content = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, temporary_name = tempfile.mkstemp(
        prefix=".ownership-", suffix=".tmp", dir=str(manifest_path.parent)
    )
    temporary_path = Path(temporary_name)
    created_identity = None  # type: Optional[Tuple[int, int]]
    try:
        with os.fdopen(fd, "wb") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
            metadata = os.fstat(output.fileno())
            created_identity = (metadata.st_dev, metadata.st_ino)
        os.link(str(temporary_path), str(manifest_path))
        temporary_path.unlink()
        _fsync_directory(manifest_path.parent)

        verified = load_ownership_manifest(manifest_path)
        if (verified.get("state") != "validated"
                or verified.get("installation_id") != document["installation_id"]):
            if created_identity is not None:
                _unlink_if_matches(manifest_path, *created_identity)
                _fsync_directory(manifest_path.parent)
            raise RuntimeError("The new ownership manifest failed read-back validation.")
        return {
            "state": "manifest_created",
            "manifest_path": str(manifest_path),
            "installation_id": document["installation_id"],
            "owned_paths": verified["owned_paths"],
            "writes_performed": True,
        }
    except BaseException:
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create the ownership manifest; default is read-only planning")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH, help="ownership manifest path")
    args = parser.parse_args()
    try:
        result = write_ownership_manifest(args.manifest) if args.write else inspect_installation(args.manifest)
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Ownership manifest: {result['state']}")
        print(f"Target: {result['manifest_path']}")
        for entry in result.get("owned_paths", []):
            print(f"Owned path: {entry['path']} ({entry['state']})")
        for blocker in result.get("blockers", []):
            print(f"Blocked: {blocker['path']} ({blocker['reason']})")
        print(f"Writes performed: {'yes' if result.get('writes_performed') else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
