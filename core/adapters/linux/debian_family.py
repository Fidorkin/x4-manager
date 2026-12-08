"""Read-only Debian-family adapter shared by Debian 10–13 targets."""

from __future__ import annotations

import shutil
import subprocess
import re
from typing import Any


class DebianFamilyAdapter:
    """Collect basic Debian-family and systemd facts without changing the host."""

    adapter_id = "linux.debian-family"
    target_releases = {"10", "11", "12", "13"}
    capabilities = {"read_systemd_unit_state", "read_systemd_version"}

    def read_systemd_version(self) -> dict[str, Any]:
        """Read the installed systemd version using its version-only command."""
        systemctl = shutil.which("systemctl")
        if not systemctl:
            return {"version": None, "observation": "systemctl_not_available"}
        try:
            result = subprocess.run(
                [systemctl, "--version"], capture_output=True, text=True,
                timeout=3, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {"version": None, "observation": "systemd_version_query_failed"}
        first_line = result.stdout.splitlines()[0] if result.stdout.splitlines() else ""
        match = re.match(r"^systemd\s+(\d+)(?:\s|$)", first_line)
        if result.returncode != 0 or match is None:
            return {"version": None, "observation": "systemd_version_unrecognized"}
        return {"version": int(match.group(1)), "observation": "read_only_query"}

    def read_service_state(self, unit_name: str) -> dict[str, Any]:
        """Read selected systemd properties. This method never changes a unit."""
        systemctl = shutil.which("systemctl")
        if not systemctl:
            return {
                "load_state": None,
                "active_state": None,
                "fragment_path": None,
                "working_directory": None,
                "exec_start": None,
                "observation": "systemctl_not_available",
            }

        try:
            result = subprocess.run(
                [systemctl, "show", "--no-pager",
                 "--property=LoadState,ActiveState,FragmentPath,WorkingDirectory,ExecStart",
                 "--", unit_name],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {
                "load_state": None,
                "active_state": None,
                "fragment_path": None,
                "working_directory": None,
                "exec_start": None,
                "observation": "systemd_query_failed",
            }

        fields = {
            "LoadState": None,
            "ActiveState": None,
            "FragmentPath": None,
            "WorkingDirectory": None,
            "ExecStart": None,
        }
        for line in result.stdout.splitlines():
            key, separator, value = line.partition("=")
            if separator and key in fields:
                fields[key] = value or None

        return {
            "load_state": fields["LoadState"],
            "active_state": fields["ActiveState"],
            "fragment_path": fields["FragmentPath"],
            "working_directory": fields["WorkingDirectory"],
            "exec_start": fields["ExecStart"],
            "observation": "read_only_query" if result.returncode == 0 else "systemd_query_failed",
        }
