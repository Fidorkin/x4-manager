"""Read and validate the Manager-owned installation manifest; change nothing."""

from __future__ import annotations

import json
import re
import stat
from pathlib import Path, PurePosixPath
from typing import Any, Optional, Tuple


MANIFEST_PATH = Path("/var/lib/x4-manager/ownership.json")
BACKUP_ROOT = Path("/var/backups/x4-manager")
MAX_MANIFEST_BYTES = 128 * 1024
MAX_OWNED_PATHS = 512
INSTALLATION_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
ALLOWED_DIRECTORY_ROOTS = (
    "/opt/x4-manager",
    "/var/lib/x4-manager",
)
ALLOWED_FILES = {
    "/etc/systemd/system/x4-manager.service",
    "/etc/nginx/conf.d/x4-manager.conf",
}
ALLOWED_SERVICES = {"x4-manager.service"}
REQUIRED_PATHS = {
    "/opt/x4-manager": "directory",
    "/var/lib/x4-manager": "directory",
    "/etc/systemd/system/x4-manager.service": "file",
    "/etc/nginx/conf.d/x4-manager.conf": "file",
}


class ManifestError(ValueError):
    pass


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError("The ownership manifest contains duplicate JSON keys.")
        result[key] = value
    return result


def _invalid(reason: str) -> dict[str, Any]:
    return {
        "state": "invalid",
        "scope_verified": False,
        "installation_id": None,
        "owned_path_count": 0,
        "present_path_count": 0,
        "missing_paths": [],
        "owned_paths": [],
        "reason": reason,
    }


def _inspect_path_components(path: Path) -> str:
    """Return present, missing, or unsafe without following symlinks."""
    if not path.is_absolute():
        return "unsafe"
    current = Path(path.anchor)
    parts = path.parts[1:]
    for index, part in enumerate(parts):
        current = current / part
        try:
            item = current.lstat()
        except FileNotFoundError:
            return "missing"
        except OSError:
            return "unsafe"
        if stat.S_ISLNK(item.st_mode):
            return "unsafe"
        if index < len(parts) - 1 and not stat.S_ISDIR(item.st_mode):
            return "unsafe"
    return "present"


def _secure_manifest_parents(path: Path) -> bool:
    current = path.parent
    while True:
        try:
            metadata = current.lstat()
        except OSError:
            return False
        if (not stat.S_ISDIR(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or metadata.st_uid != 0
                or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
            return False
        parent = current.parent
        if parent == current:
            return True
        current = parent


def _validate_owned_path(value: Any) -> Optional[Tuple[str, str]]:
    if not isinstance(value, dict):
        return None
    raw_path = value.get("path")
    kind = value.get("kind")
    if not isinstance(raw_path, str) or not isinstance(kind, str) or kind not in {"file", "directory"}:
        return None
    candidate = PurePosixPath(raw_path)
    if not candidate.is_absolute() or ".." in candidate.parts or "." in candidate.parts:
        return None
    if str(candidate) != raw_path:
        return None

    is_allowed_directory = any(
        raw_path == root or raw_path.startswith(root + "/")
        for root in ALLOWED_DIRECTORY_ROOTS
    )
    is_allowed_file = raw_path in ALLOWED_FILES
    if not (is_allowed_directory or is_allowed_file):
        return None
    if is_allowed_file and kind != "file":
        return None
    if raw_path in ALLOWED_DIRECTORY_ROOTS and kind != "directory":
        return None
    return raw_path, kind


def load_ownership_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    """Validate the root-owned manifest and constrain its declared scope."""
    path_state = _inspect_path_components(path)
    if path_state == "missing":
        return {
            "state": "missing",
            "scope_verified": False,
            "installation_id": None,
            "owned_path_count": 0,
            "present_path_count": 0,
            "missing_paths": [],
            "owned_paths": [],
            "reason": "No Manager ownership manifest was found.",
        }
    if path_state == "unsafe":
        return _invalid("A manifest path component is a symlink, inaccessible, or not a directory.")
    if not _secure_manifest_parents(path):
        return _invalid("The ownership manifest is stored under a directory not protected from unprivileged writes.")
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return {
            "state": "missing",
            "scope_verified": False,
            "installation_id": None,
            "owned_path_count": 0,
            "present_path_count": 0,
            "missing_paths": [],
            "owned_paths": [],
            "reason": "No Manager ownership manifest was found.",
        }
    except OSError:
        return _invalid("The Manager ownership manifest could not be inspected.")

    if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        return _invalid("The ownership manifest must be a regular file, not a symlink.")
    if metadata.st_uid != 0:
        return _invalid("The ownership manifest is not owned by root.")
    if metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        return _invalid("The ownership manifest is writable by group or other users.")
    if metadata.st_size > MAX_MANIFEST_BYTES:
        return _invalid("The ownership manifest exceeds the size limit.")

    try:
        raw = path.read_bytes()
    except OSError:
        return _invalid("The ownership manifest could not be read.")
    if len(raw) > MAX_MANIFEST_BYTES:
        return _invalid("The ownership manifest exceeds the size limit.")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, ManifestError):
        return _invalid("The ownership manifest is not valid UTF-8 JSON.")
    if not isinstance(document, dict):
        return _invalid("The ownership manifest root must be an object.")
    if document.get("schema_version") != 1 or document.get("manager_id") != "x4-manager":
        return _invalid("The ownership manifest schema or Manager ID is unsupported.")

    installation_id = document.get("installation_id")
    if not isinstance(installation_id, str) or not INSTALLATION_ID_PATTERN.fullmatch(installation_id):
        return _invalid("The ownership manifest installation ID is missing or malformed.")

    services = document.get("owned_services")
    if (not isinstance(services, list)
            or any(not isinstance(service, str) or service not in ALLOWED_SERVICES
                   for service in services)
            or len(services) != len(set(services))
            or "x4-manager.service" not in services):
        return _invalid("The ownership manifest service list is invalid or incomplete.")

    entries = document.get("owned_paths")
    if not isinstance(entries, list) or not entries or len(entries) > MAX_OWNED_PATHS:
        return _invalid("The ownership manifest path inventory is missing or exceeds its limit.")
    owned: dict[str, str] = {}
    for entry in entries:
        validated = _validate_owned_path(entry)
        if validated is None:
            return _invalid("The ownership manifest contains a path outside the allowed Manager scope.")
        owned_path, kind = validated
        if owned_path in owned:
            return _invalid("The ownership manifest contains duplicate paths.")
        owned[owned_path] = kind

    for required_path, required_kind in REQUIRED_PATHS.items():
        if owned.get(required_path) != required_kind:
            return _invalid("The ownership manifest does not declare all required Manager roots.")

    missing_paths = []
    unsafe_paths = []
    present_count = 0
    path_records = []
    for owned_path, expected_kind in sorted(owned.items()):
        entry_state = _inspect_path_components(Path(owned_path))
        if entry_state == "missing":
            missing_paths.append(owned_path)
            path_records.append({"path": owned_path, "kind": expected_kind, "state": "missing"})
            continue
        if entry_state == "unsafe":
            unsafe_paths.append(owned_path)
            path_records.append({"path": owned_path, "kind": expected_kind, "state": "unsafe"})
            continue
        current = Path(owned_path).lstat()
        actual_kind = "directory" if stat.S_ISDIR(current.st_mode) else (
            "file" if stat.S_ISREG(current.st_mode) else "other"
        )
        if actual_kind != expected_kind:
            unsafe_paths.append(owned_path)
            path_records.append({"path": owned_path, "kind": expected_kind, "state": "wrong_type"})
            continue
        present_count += 1
        path_records.append({"path": owned_path, "kind": expected_kind, "state": "present"})

    if unsafe_paths:
        return {
            "state": "unsafe_paths_detected",
            "scope_verified": False,
            "installation_id": installation_id,
            "owned_path_count": len(owned),
            "present_path_count": present_count,
            "missing_paths": missing_paths,
            "unsafe_paths": unsafe_paths,
            "owned_paths": path_records,
            "reason": "One or more declared Manager paths are symlinks, inaccessible, or have a different type.",
        }

    return {
        "state": "validated_with_missing_entries" if missing_paths else "validated",
        "scope_verified": True,
        "installation_id": installation_id,
        "owned_path_count": len(owned),
        "present_path_count": present_count,
        "missing_paths": missing_paths,
        "owned_paths": path_records,
        "reason": "The root-owned manifest is valid and all declared paths stay within Manager-owned scope.",
    }
