"""Install and start only the X4 Manager systemd unit.

This module is an explicit installer component. Importing it performs no work.
It uses the bundled, validated unit and refuses to replace an existing unit or
an existing enablement link.
"""

from __future__ import annotations

import os
import stat
import subprocess
import time
from pathlib import Path
from typing import Any, Optional, Tuple

from host_report import probe_manager_api
from service_unit import validate_unit_content


UNIT_NAME = "x4-manager.service"
UNIT_PATH = Path("/etc/systemd/system/x4-manager.service")
WANTS_LINK = Path("/etc/systemd/system/multi-user.target.wants/x4-manager.service")
TEMPLATE_PATH = Path(__file__).with_name("systemd") / UNIT_NAME
MAX_TEMPLATE_BYTES = 32 * 1024


class ServiceActivationError(RuntimeError):
    """The Manager systemd service could not be activated safely."""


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


def _read_template() -> bytes:
    try:
        metadata = TEMPLATE_PATH.lstat()
        if (not stat.S_ISREG(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or metadata.st_size > MAX_TEMPLATE_BYTES):
            raise ServiceActivationError("The bundled systemd unit template is unsafe or too large.")
        content = TEMPLATE_PATH.read_bytes()
    except OSError as error:
        raise ServiceActivationError("The bundled systemd unit template is unavailable.") from error
    if validate_unit_content(content).get("state") != "valid_read_only_template":
        raise ServiceActivationError("The bundled systemd unit does not match the reviewed template.")
    return content


def _remove_if_same_inode(path: Path, identity: Tuple[int, int]) -> bool:
    try:
        current = path.lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if ((current.st_dev, current.st_ino) != identity
            or not stat.S_ISREG(current.st_mode)):
        return False
    try:
        path.unlink()
        parent_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
        return True
    except OSError:
        return False


def _remove_if_same_enablement_link(identity: Optional[Tuple[int, int]]) -> bool:
    try:
        current = WANTS_LINK.lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if (identity is None
            or (current.st_dev, current.st_ino) != identity
            or not stat.S_ISLNK(current.st_mode)):
        return False
    try:
        if os.readlink(str(WANTS_LINK)) != "../x4-manager.service":
            return False
        WANTS_LINK.unlink()
        parent_fd = os.open(str(WANTS_LINK.parent), os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
        return True
    except OSError:
        return False


def _run_systemctl(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["/bin/systemctl", *arguments],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
        close_fds=True,
    )


def activate_manager_service() -> dict[str, Any]:
    """Write, enable, and start only ``x4-manager.service``.

    On failure this function attempts to stop/disable only the Manager unit,
    removes only the unit file created by this call, and reloads systemd's unit
    cache. It never invokes commands for Klipper, Moonraker, or other services.
    """
    if os.geteuid() != 0:
        raise ServiceActivationError("Installing the Manager service requires root privileges.")
    if not _protected_directory(UNIT_PATH.parent):
        raise ServiceActivationError("The systemd unit directory is missing or unsafe.")
    if not _protected_directory(WANTS_LINK.parent):
        raise ServiceActivationError("The systemd enablement directory is missing or unsafe.")
    if UNIT_PATH.exists() or UNIT_PATH.is_symlink():
        raise ServiceActivationError("The Manager unit path already exists; refusing to overwrite it.")
    if WANTS_LINK.exists() or WANTS_LINK.is_symlink():
        raise ServiceActivationError("A Manager enablement link already exists; refusing to replace it.")

    content = _read_template()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(UNIT_PATH), flags, 0o644)
    except FileExistsError as error:
        raise ServiceActivationError("The Manager unit path appeared during installation.") from error
    except OSError as error:
        raise ServiceActivationError("Could not stage the Manager systemd unit.") from error

    identity: Optional[Tuple[int, int]] = None
    enablement_identity: Optional[Tuple[int, int]] = None
    try:
        created = os.fstat(descriptor)
        identity = (created.st_dev, created.st_ino)
        os.fchmod(descriptor, 0o644)
        os.fchown(descriptor, 0, 0)
        with os.fdopen(descriptor, "wb", closefd=True) as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        parent_fd = os.open(str(UNIT_PATH.parent), os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    except BaseException as error:
        try:
            os.close(descriptor)
        except OSError:
            pass
        if identity is not None:
            _remove_if_same_inode(UNIT_PATH, identity)
        if not isinstance(error, OSError):
            raise
        raise ServiceActivationError("Could not securely write the Manager systemd unit.") from error

    try:
        try:
            os.symlink("../x4-manager.service", str(WANTS_LINK))
        except FileExistsError as error:
            raise ServiceActivationError("The Manager enablement link appeared during installation.") from error
        link_info = WANTS_LINK.lstat()
        enablement_identity = (link_info.st_dev, link_info.st_ino)
        wants_fd = os.open(str(WANTS_LINK.parent), os.O_RDONLY)
        try:
            os.fsync(wants_fd)
        finally:
            os.close(wants_fd)
        reloaded = _run_systemctl("daemon-reload")
        if reloaded.returncode != 0:
            raise ServiceActivationError("systemd could not reload its unit definitions.")
        started = _run_systemctl("start", UNIT_NAME)
        if started.returncode != 0:
            raise ServiceActivationError("systemd could not start the Manager service.")
        active = _run_systemctl("is-active", "--quiet", UNIT_NAME)
        if active.returncode != 0:
            raise ServiceActivationError("The Manager service did not become active.")
        health = {"state": "unavailable"}
        for attempt in range(5):
            health = probe_manager_api()
            if health.get("state") == "healthy":
                break
            if attempt < 4:
                time.sleep(0.5)
        if health.get("state") != "healthy":
            raise ServiceActivationError("The Manager API did not pass its local health check.")
    except BaseException as error:
        try:
            _run_systemctl("stop", UNIT_NAME)
        except BaseException:
            pass
        link_removed = _remove_if_same_enablement_link(enablement_identity)
        removed = identity is not None and _remove_if_same_inode(UNIT_PATH, identity)
        try:
            _run_systemctl("daemon-reload")
        except BaseException:
            pass
        suffix = "" if removed and link_removed else " Installed service files need manual review."
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        if isinstance(error, ServiceActivationError):
            raise ServiceActivationError(str(error) + suffix) from error
        if not isinstance(error, (OSError, subprocess.SubprocessError)):
            raise
        raise ServiceActivationError("systemd activation failed." + suffix) from error

    return {
        "state": "service_active",
        "unit": UNIT_NAME,
        "unit_path": str(UNIT_PATH),
        "enabled": True,
        "active": True,
        "api_health": health["state"],
        "writes_performed": True,
    }


def deactivate_manager_service() -> dict[str, Any]:
    """Stop and remove only the exact bundled X4 Manager unit and enablement link.

    This is a rollback/removal primitive, not a complete uninstall. Callers must
    first validate the ownership manifest and obtain explicit confirmation.
    """
    if os.geteuid() != 0:
        raise ServiceActivationError("Removing the Manager service requires root privileges.")
    if not _protected_directory(UNIT_PATH.parent) or not _protected_directory(WANTS_LINK.parent):
        raise ServiceActivationError("The systemd unit or enablement directory is missing or unsafe.")

    template = _read_template()
    try:
        unit_info = UNIT_PATH.lstat()
    except OSError as error:
        raise ServiceActivationError("The Manager systemd unit is missing or cannot be inspected.") from error
    if (not stat.S_ISREG(unit_info.st_mode)
            or unit_info.st_uid != 0
            or unit_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
            or unit_info.st_size > MAX_TEMPLATE_BYTES):
        raise ServiceActivationError("The installed Manager unit is unsafe; refusing to remove it.")
    try:
        installed = UNIT_PATH.read_bytes()
    except OSError as error:
        raise ServiceActivationError("The installed Manager unit cannot be read.") from error
    if installed != template:
        raise ServiceActivationError("The installed Manager unit differs from the bundled template.")

    link_identity: Optional[Tuple[int, int]] = None
    try:
        link_info = WANTS_LINK.lstat()
    except FileNotFoundError:
        link_info = None
    except OSError as error:
        raise ServiceActivationError("The Manager enablement link cannot be inspected.") from error
    if link_info is not None:
        if (not stat.S_ISLNK(link_info.st_mode)
                or link_info.st_uid != 0
                or os.readlink(str(WANTS_LINK)) != "../x4-manager.service"):
            raise ServiceActivationError("The Manager enablement path is not the expected systemd link.")
        link_identity = (link_info.st_dev, link_info.st_ino)

    try:
        active = _run_systemctl("is-active", "--quiet", UNIT_NAME)
        if active.returncode == 0:
            stopped = _run_systemctl("stop", UNIT_NAME)
            if stopped.returncode != 0:
                raise ServiceActivationError("systemd could not stop only the X4 Manager service.")
        elif active.returncode != 3:
            raise ServiceActivationError("systemd could not determine the Manager service state.")

        if link_identity is not None and not _remove_if_same_enablement_link(link_identity):
            raise ServiceActivationError("The Manager enablement link changed during removal.")
        unit_identity = (unit_info.st_dev, unit_info.st_ino)
        if not _remove_if_same_inode(UNIT_PATH, unit_identity):
            raise ServiceActivationError("The Manager unit changed during removal.")
        reloaded = _run_systemctl("daemon-reload")
        if reloaded.returncode != 0:
            raise ServiceActivationError("systemd could not reload after removing the Manager unit.")
    except (OSError, subprocess.SubprocessError) as error:
        raise ServiceActivationError("Could not safely remove the Manager systemd unit.") from error

    return {
        "state": "service_removed",
        "unit": UNIT_NAME,
        "unit_path": str(UNIT_PATH),
        "enabled": False,
        "active": False,
        "writes_performed": True,
    }
