#!/usr/bin/env python3
"""Read and validate the bundled X4 Manager systemd unit; make no changes."""

from __future__ import annotations

import argparse
import json
import re
import stat
from pathlib import Path
from typing import Dict, Optional


UNIT_FILE = Path(__file__).with_name("systemd") / "x4-manager.service"
BUILD_INFO_FILE = Path(__file__).with_name("build_info.json")
MAX_UNIT_BYTES = 32 * 1024
MAX_ACCOUNT_DB_BYTES = 1024 * 1024
KEY_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")
EXPECTED = {
    "Unit": {
        "Description": "X4 Manager local system API",
        "After": "network.target",
    },
    "Service": {
        "Type": "simple",
        "DynamicUser": "yes",
        "WorkingDirectory": "/opt/x4-manager",
        "ExecStart": "/usr/bin/python3 /opt/x4-manager/core/api_server.py --port 8081",
        "Restart": "on-failure",
        "RestartSec": "3s",
        "NoNewPrivileges": "yes",
        "PrivateTmp": "yes",
        "PrivateDevices": "yes",
        "ProtectSystem": "strict",
        "ProtectHome": "yes",
        "ProtectKernelTunables": "yes",
        "ProtectKernelModules": "yes",
        "ProtectControlGroups": "yes",
        "RestrictAddressFamilies": "AF_UNIX AF_INET",
        "CapabilityBoundingSet": "",
        "UMask": "0077",
    },
    "Install": {"WantedBy": "multi-user.target"},
}


def validate_unit_content(content: bytes) -> Dict[str, object]:
    """Require the precise non-privileged, loopback-only service template."""
    if len(content) > MAX_UNIT_BYTES:
        return {"state": "invalid", "reason": "unit_file_too_large"}
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return {"state": "invalid", "reason": "unit_file_not_utf8"}

    sections: Dict[str, Dict[str, str]] = {}
    current: Optional[str] = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            if section not in EXPECTED or section in sections:
                return {"state": "invalid", "reason": "unexpected_or_duplicate_section"}
            current = section
            sections[section] = {}
            continue
        if current is None or "=" not in line or "\\" in line:
            return {"state": "invalid", "reason": "malformed_or_continued_directive"}
        key, _separator, value = line.partition("=")
        if not KEY_PATTERN.fullmatch(key) or key in sections[current]:
            return {"state": "invalid", "reason": "invalid_or_duplicate_directive"}
        sections[current][key] = value.strip()

    if sections != EXPECTED:
        return {
            "state": "invalid",
            "reason": "unit_directives_do_not_match_safe_template",
            "missing_sections": sorted(set(EXPECTED) - set(sections)),
            "unexpected_sections": sorted(set(sections) - set(EXPECTED)),
            "section_differences": _section_differences(sections),
        }
    return {
        "state": "valid_read_only_template",
        "service": "x4-manager.service",
        "run_as": "systemd_dynamic_user",
        "writes_performed": False,
    }


def assess_systemd_version(observation: object) -> Dict[str, object]:
    """Require the oldest systemd version that supports this template's directives."""
    minimum = _minimum_systemd_version()
    if minimum is None:
        return {"state": "unknown", "minimum_version": None,
                "reason": "minimum_systemd_version_metadata_invalid_or_unavailable"}
    if not isinstance(observation, dict) or observation.get("observation") != "read_only_query":
        return {"state": "unknown", "minimum_version": minimum,
                "reason": "systemd_version_unavailable"}
    version = observation.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return {"state": "unknown", "minimum_version": minimum,
                "reason": "systemd_version_invalid"}
    return {
        "state": "compatible" if version >= minimum else "too_old",
        "version": version,
        "minimum_version": minimum,
        "reason": None if version >= minimum else "systemd_version_below_minimum",
    }


def _minimum_systemd_version() -> Optional[int]:
    """Read the core-wide minimum version; missing or malformed metadata fails closed."""
    try:
        metadata = json.loads(BUILD_INFO_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(metadata, dict):
        return None
    minimum = metadata.get("minimum_systemd_version")
    if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 1:
        return None
    return minimum


def inspect_dynamic_identity_name(
        username: str = "x4-manager",
        passwd_path: Path = Path("/etc/passwd"),
        group_path: Path = Path("/etc/group"),
        nsswitch_path: Path = Path("/etc/nsswitch.conf")) -> Dict[str, object]:
    """Block static name collisions before systemd may reuse a persistent identity."""
    try:
        nsswitch = nsswitch_path.read_text(encoding="utf-8")
        account_files = (passwd_path.read_bytes(), group_path.read_bytes())
    except (OSError, UnicodeDecodeError):
        return {"state": "unknown", "reason": "account_database_unavailable"}
    if any(len(content) > MAX_ACCOUNT_DB_BYTES for content in account_files):
        return {"state": "unknown", "reason": "account_database_too_large"}

    sources = {}
    try:
        for raw_line in nsswitch.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            database, value = line.split(":", 1)
            if database.strip() in {"passwd", "group"}:
                sources[database.strip()] = value.split()
    except (TypeError, ValueError):
        return {"state": "unknown", "reason": "account_lookup_policy_invalid"}
    if set(sources) != {"passwd", "group"}:
        return {"state": "unknown", "reason": "account_lookup_policy_incomplete"}
    if any(not provider or any(item not in {"files", "systemd"} for item in provider)
           for provider in sources.values()):
        return {"state": "unknown", "reason": "external_account_provider_configured"}

    for label, content in zip(("user", "group"), account_files):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return {"state": "unknown", "reason": "account_database_not_utf8"}
        for raw_line in text.splitlines():
            if not raw_line or raw_line.startswith("#"):
                continue
            if ":" not in raw_line:
                return {"state": "unknown", "reason": "account_database_malformed"}
            record_name = raw_line.split(":", 1)[0]
            if record_name == username:
                return {"state": "collision", "reason": "persistent_{}_name_exists".format(label)}
            if record_name in {"+", "-"} or record_name.startswith("+"):
                return {"state": "unknown", "reason": "compat_account_lookup_configured"}
    return {"state": "available", "reason": None}


def _section_differences(sections: Dict[str, Dict[str, str]]) -> Dict[str, Dict[str, str]]:
    differences: Dict[str, Dict[str, str]] = {}
    for section in sorted(set(EXPECTED) | set(sections)):
        expected = EXPECTED.get(section, {})
        actual = sections.get(section, {})
        changes: Dict[str, str] = {}
        for key in sorted(set(expected) | set(actual)):
            if expected.get(key) != actual.get(key):
                changes[key] = "missing_or_mismatched" if key not in actual else "unexpected_or_mismatched"
        if changes:
            differences[section] = changes
    return differences


def inspect_unit(path: Path = UNIT_FILE) -> Dict[str, object]:
    try:
        path = path.absolute()
        current = Path(path.anchor)
        parts = path.parts[1:]
        metadata = None
        for index, part in enumerate(parts):
            current = current / part
            metadata = current.lstat()
            if stat.S_ISLNK(metadata.st_mode):
                return {"state": "invalid", "reason": "unit_path_has_symlink"}
            if index < len(parts) - 1 and not stat.S_ISDIR(metadata.st_mode):
                return {"state": "invalid", "reason": "unit_path_parent_not_directory"}
        if metadata is None or not stat.S_ISREG(metadata.st_mode):
            return {"state": "invalid", "reason": "unit_file_not_regular"}
        if metadata.st_size > MAX_UNIT_BYTES:
            return {"state": "invalid", "reason": "unit_file_too_large"}
        return validate_unit_content(path.read_bytes())
    except OSError:
        return {"state": "unavailable", "reason": "unit_file_unreadable"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--unit", type=Path, default=UNIT_FILE, help="unit template to inspect")
    args = parser.parse_args()
    result = inspect_unit(args.unit)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("X4 Manager service unit: {}".format(result["state"]))
        if result.get("reason"):
            print("Note: {}".format(result["reason"]))
        print("Writes performed: no")
    return 0 if result["state"] == "valid_read_only_template" else 1


if __name__ == "__main__":
    raise SystemExit(main())
