#!/usr/bin/env python3
"""Read-only preflight for the Manager's dedicated LAN Nginx proxy."""

from __future__ import annotations

import re
import shutil
import stat
from pathlib import Path
from typing import Any

from adapters.linux.debian_family import DebianFamilyAdapter


NGINX = Path("/usr/sbin/nginx")
MAIN_CONFIG = Path("/etc/nginx/nginx.conf")
CONF_DIRECTORY = Path("/etc/nginx/conf.d")
PROXY_FILE = CONF_DIRECTORY / "x4-manager.conf"
MAX_MAIN_CONFIG_BYTES = 256 * 1024
INCLUDE_PATTERN = re.compile(r"^\s*include\s+/etc/nginx/conf\.d/\*\.conf\s*;\s*$")


def _inspect(path: Path) -> str:
    """Return regular_file, directory, missing, or unsafe without following links."""
    if not path.is_absolute():
        return "unsafe"
    current = Path(path.anchor)
    for index, part in enumerate(path.parts[1:]):
        current = current / part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            return "missing"
        except OSError:
            return "unsafe"
        if stat.S_ISLNK(metadata.st_mode):
            return "unsafe"
        is_final = index == len(path.parts[1:]) - 1
        if not is_final and not stat.S_ISDIR(metadata.st_mode):
            return "unsafe"
        if is_final:
            if stat.S_ISREG(metadata.st_mode):
                return "regular_file"
            if stat.S_ISDIR(metadata.st_mode):
                return "directory"
            return "unsafe"
    return "missing"


def collect_preflight() -> dict[str, Any]:
    """Check only whether the known Nginx integration can be installed safely."""
    reasons: list[str] = []
    nginx_executable = shutil.which(str(NGINX))
    if nginx_executable is None:
        reasons.append("nginx_binary_missing")

    main_state = _inspect(MAIN_CONFIG)
    directory_state = _inspect(CONF_DIRECTORY)
    proxy_state = _inspect(PROXY_FILE)
    if main_state != "regular_file":
        reasons.append("nginx_main_config_unavailable")
    if directory_state != "directory":
        reasons.append("nginx_conf_directory_unavailable")
    if proxy_state != "missing":
        reasons.append("manager_proxy_path_already_exists_or_is_unsafe")

    includes_proxy = False
    if main_state == "regular_file":
        try:
            metadata = MAIN_CONFIG.lstat()
            if metadata.st_size > MAX_MAIN_CONFIG_BYTES:
                reasons.append("nginx_main_config_too_large")
            else:
                text = MAIN_CONFIG.read_text(encoding="utf-8", errors="replace")
                includes_proxy = any(
                    INCLUDE_PATTERN.fullmatch(line.split("#", 1)[0])
                    for line in text.splitlines()
                )
                if not includes_proxy:
                    reasons.append("nginx_conf_directory_not_included")
        except OSError:
            reasons.append("nginx_main_config_unreadable")

    service = DebianFamilyAdapter().read_service_state("nginx.service")
    service_active = (
        service.get("observation") == "read_only_query"
        and service.get("load_state") == "loaded"
        and service.get("active_state") == "active"
    )
    if not service_active:
        reasons.append("nginx_service_not_active")

    return {
        "state": "ready" if not reasons else "blocked",
        "proxy_file": str(PROXY_FILE),
        "proxy_file_observation": proxy_state,
        "conf_directory_observation": directory_state,
        "main_config_observation": main_state,
        "conf_directory_included": includes_proxy,
        "config_check": {"state": "not_run_by_read_only_preflight"},
        "service": {
            "load_state": service.get("load_state"),
            "active_state": service.get("active_state"),
            "observation": service.get("observation"),
        },
        "reasons": reasons,
        "writes_performed": False,
    }
