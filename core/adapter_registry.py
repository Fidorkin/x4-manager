#!/usr/bin/env python3
"""Validate and list adapter descriptors bundled with the X4 Manager core."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any


ADAPTER_ROOT = Path(__file__).with_name("adapters")
MANIFEST_NAME = "manifest.json"
MAX_JSON_BYTES = 128 * 1024
ADAPTER_API_VERSION = 1
ALLOWED_KINDS = {"printer", "linux"}
ADAPTER_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
CAPABILITY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class RegistryError(ValueError):
    pass


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RegistryError("JSON object contains duplicate keys")
        result[key] = value
    return result


def _read_json(path: Path) -> dict[str, Any]:
    if path.is_symlink():
        raise RegistryError("symbolic links are not allowed")
    try:
        if path.stat().st_size > MAX_JSON_BYTES:
            raise RegistryError("JSON file exceeds the size limit")
        raw = path.read_bytes()
    except OSError as error:
        raise RegistryError("file cannot be read") from error
    if len(raw) > MAX_JSON_BYTES:
        raise RegistryError("JSON file exceeds the size limit")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, RegistryError) as error:
        raise RegistryError("file is not valid UTF-8 JSON") from error
    if not isinstance(data, dict):
        raise RegistryError("JSON root must be an object")
    return data


def _descriptor_path(root: Path, relative_path: str) -> Path:
    candidate = PurePosixPath(relative_path)
    if candidate.is_absolute() or not candidate.parts or ".." in candidate.parts:
        raise RegistryError("descriptor path is not a safe relative path")
    if candidate.suffix != ".json":
        raise RegistryError("descriptor must be a JSON file")

    root_resolved = root.resolve()
    path = root.joinpath(*candidate.parts)
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root_resolved)
    except (OSError, ValueError) as error:
        raise RegistryError("descriptor path is missing or escapes the adapter bundle") from error
    if path.is_symlink() or not resolved.is_file():
        raise RegistryError("descriptor must be a regular bundled file")
    return resolved


def load_registry(root: Path = ADAPTER_ROOT) -> dict[str, Any]:
    """Return validated local descriptors; never imports or executes adapter code."""
    errors: list[str] = []
    adapters: list[dict[str, Any]] = []
    try:
        manifest_path = root / MANIFEST_NAME
        manifest = _read_json(manifest_path)
        if manifest.get("schema_version") != 1:
            raise RegistryError("unsupported manifest schema")
        if manifest.get("adapter_api_version") != ADAPTER_API_VERSION:
            raise RegistryError("adapter API version is not supported by this core")
        if manifest.get("bundle_policy") != "all descriptors are shipped with the core; no network retrieval":
            raise RegistryError("manifest does not declare the offline bundle policy")
        entries = manifest.get("adapters")
        if not isinstance(entries, list) or not entries:
            raise RegistryError("manifest must contain at least one adapter")

        seen_ids: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise RegistryError("manifest adapter entry must be an object")
            adapter_id = entry.get("adapter_id")
            kind = entry.get("kind")
            if not isinstance(adapter_id, str) or not ADAPTER_ID_PATTERN.fullmatch(adapter_id):
                raise RegistryError("adapter ID is missing or invalid")
            if adapter_id in seen_ids:
                raise RegistryError("duplicate adapter ID")
            seen_ids.add(adapter_id)
            if kind not in ALLOWED_KINDS:
                raise RegistryError("adapter kind is not supported")
            expected_hash = entry.get("sha256")
            if not isinstance(expected_hash, str) or not SHA256_PATTERN.fullmatch(expected_hash):
                raise RegistryError("adapter hash is missing or invalid")
            relative_path = entry.get("descriptor")
            if not isinstance(relative_path, str):
                raise RegistryError("adapter descriptor path is missing")

            descriptor_path = _descriptor_path(root, relative_path)
            content = descriptor_path.read_bytes()
            if len(content) > MAX_JSON_BYTES:
                raise RegistryError("descriptor exceeds the size limit")
            actual_hash = hashlib.sha256(content).hexdigest()
            if not hmac.compare_digest(actual_hash, expected_hash):
                raise RegistryError("adapter descriptor hash does not match the manifest")
            try:
                descriptor = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_json_object)
            except (UnicodeDecodeError, json.JSONDecodeError, RegistryError) as error:
                raise RegistryError("adapter descriptor is not valid UTF-8 JSON") from error
            if not isinstance(descriptor, dict):
                raise RegistryError("adapter descriptor root must be an object")
            if (descriptor.get("adapter_id") != adapter_id
                    or descriptor.get("kind") != kind
                    or descriptor.get("adapter_api_version") != ADAPTER_API_VERSION
                    or descriptor.get("offline_required") is not True):
                raise RegistryError("descriptor identity or offline requirement does not match")
            if descriptor.get("implementation_state") not in {"planned", "implemented"}:
                raise RegistryError("descriptor implementation state is invalid")
            capabilities = descriptor.get("capabilities")
            if (not isinstance(capabilities, list)
                    or any(not isinstance(value, str)
                           or not CAPABILITY_PATTERN.fullmatch(value)
                           for value in capabilities)
                    or len(capabilities) != len(set(capabilities))):
                raise RegistryError("descriptor capabilities must be unique valid strings")
            notes = descriptor.get("notes", [])
            if not isinstance(notes, list) or any(not isinstance(value, str) for value in notes):
                raise RegistryError("descriptor notes must be a list of strings")
            metadata_keys = (
                "model_id", "base_family", "identity_method",
                "target_debian_base_releases", "target_releases", "capabilities",
            )
            adapters.append({
                "adapter_id": adapter_id,
                "kind": kind,
                "implementation_state": descriptor.get("implementation_state", "unknown"),
                "display_name": descriptor.get("display_name", adapter_id),
                "descriptor": relative_path,
                "sha256": actual_hash,
                "metadata": {key: descriptor[key] for key in metadata_keys if key in descriptor},
            })
    except RegistryError as error:
        errors.append(str(error))
    except OSError:
        errors.append("adapter registry could not be read")

    if errors:
        return {"state": "invalid", "adapter_api_version": ADAPTER_API_VERSION,
                "bundled_adapters": [], "errors": errors}
    return {"state": "validated", "adapter_api_version": ADAPTER_API_VERSION,
            "bundled_adapters": adapters, "errors": []}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the registry as JSON")
    args = parser.parse_args()
    registry = load_registry()
    if args.json:
        print(json.dumps(registry, ensure_ascii=False, indent=2))
    else:
        print("X4 Manager bundled adapter registry")
        print(f"Status: {registry['state']}")
        for adapter in registry["bundled_adapters"]:
            print(f"{adapter['adapter_id']} — {adapter['display_name']} ({adapter['implementation_state']})")
        for error in registry["errors"]:
            print(f"Error: {error}")
        print("Adapter code is not executed by this listing command.")
    return 0 if registry["state"] == "validated" else 1


if __name__ == "__main__":
    raise SystemExit(main())
