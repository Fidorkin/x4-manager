"""Install the Manager-owned Nginx proxy only after validating the full config.

This module is an explicit installer component. Importing it performs no work.
It never edits Nginx's main configuration and only creates the dedicated
``x4-manager.conf`` file when that exact path is absent.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any, Optional, Tuple


NGINX = Path("/usr/sbin/nginx")
PROXY_FILE = Path("/etc/nginx/conf.d/x4-manager.conf")
TEMPLATE_FILE = Path(__file__).with_name("nginx") / "x4-manager.conf"
MAX_TEMPLATE_BYTES = 16 * 1024


class NginxActivationError(RuntimeError):
    """The Manager proxy could not be activated without ambiguity."""


def _protected_directory(path: Path) -> bool:
    """Require every directory component to be root-owned and non-writable."""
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


def _read_template(path: Path = TEMPLATE_FILE) -> bytes:
    try:
        metadata = path.lstat()
        if (not stat.S_ISREG(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or metadata.st_size > MAX_TEMPLATE_BYTES):
            raise NginxActivationError("The bundled Nginx proxy template is unsafe or too large.")
        content = path.read_bytes()
    except OSError as error:
        raise NginxActivationError("The bundled Nginx proxy template is unavailable.") from error
    if not content or len(content) > MAX_TEMPLATE_BYTES:
        raise NginxActivationError("The bundled Nginx proxy template is empty or too large.")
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
        directory_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return True
    except OSError:
        return False


def activate_proxy() -> dict[str, Any]:
    """Create the dedicated proxy, validate Nginx, then reload only Nginx.

    The configured proxy path must be absent. Any validation or reload failure
    removes only the file created by this call, provided its inode still
    matches. Existing Nginx files and the main config are never changed.
    """
    if os.geteuid() != 0:
        raise NginxActivationError("Nginx proxy installation requires root privileges.")
    if not _protected_directory(PROXY_FILE.parent):
        raise NginxActivationError("The Nginx configuration directory is missing or unsafe.")
    if PROXY_FILE.exists() or PROXY_FILE.is_symlink():
        raise NginxActivationError("The Manager Nginx proxy path already exists; refusing to overwrite it.")
    if not shutil.which(str(NGINX)):
        raise NginxActivationError("The Nginx executable is unavailable.")
    content = _read_template()

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(PROXY_FILE), flags, 0o640)
    except FileExistsError as error:
        raise NginxActivationError("The Manager Nginx proxy path appeared during installation.") from error
    except OSError as error:
        raise NginxActivationError("Could not stage the Manager Nginx proxy file.") from error

    identity: Optional[Tuple[int, int]] = None
    try:
        created = os.fstat(descriptor)
        identity = (created.st_dev, created.st_ino)
        os.fchmod(descriptor, 0o640)
        os.fchown(descriptor, 0, 0)
        with os.fdopen(descriptor, "wb", closefd=True) as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        directory_fd = os.open(str(PROXY_FILE.parent), os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException as error:
        try:
            os.close(descriptor)
        except OSError:
            pass
        if identity is not None:
            _remove_if_same_inode(PROXY_FILE, identity)
        if not isinstance(error, OSError):
            raise
        raise NginxActivationError("Could not securely write the Manager Nginx proxy file.") from error

    try:
        checked = subprocess.run(
            [str(NGINX), "-t"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
            close_fds=True,
        )
    except BaseException as error:
        cleaned = identity is not None and _remove_if_same_inode(PROXY_FILE, identity)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        if not isinstance(error, (OSError, subprocess.SubprocessError)):
            raise
        raise NginxActivationError(
            "Nginx configuration validation could not run; staged proxy cleanup {}.".format(
                "succeeded" if cleaned else "needs manual review"
            )
        ) from error

    if checked.returncode != 0:
        cleaned = identity is not None and _remove_if_same_inode(PROXY_FILE, identity)
        raise NginxActivationError(
            "Nginx rejected the staged proxy configuration; staged proxy cleanup {}.".format(
                "succeeded" if cleaned else "needs manual review"
            )
        )

    try:
        reloaded = subprocess.run(
            ["/bin/systemctl", "reload", "nginx.service"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
            close_fds=True,
        )
    except BaseException as error:
        cleaned = identity is not None and _remove_if_same_inode(PROXY_FILE, identity)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        if not isinstance(error, (OSError, subprocess.SubprocessError)):
            raise
        raise NginxActivationError(
            "Nginx reload could not run; staged proxy cleanup {}.".format(
                "succeeded" if cleaned else "needs manual review"
            )
        ) from error

    if reloaded.returncode != 0:
        cleaned = identity is not None and _remove_if_same_inode(PROXY_FILE, identity)
        raise NginxActivationError(
            "Nginx reload failed; staged proxy cleanup {}.".format(
                "succeeded" if cleaned else "needs manual review"
            )
        )

    return {
        "state": "proxy_activated",
        "path": str(PROXY_FILE),
        "nginx_config_test": "passed",
        "nginx_reloaded": True,
        "writes_performed": True,
    }


def _restore_proxy(content: bytes) -> bool:
    """Restore the exact bundled proxy after a failed removal check."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(PROXY_FILE), flags, 0o640)
    except OSError:
        return False
    try:
        os.fchmod(descriptor, 0o640)
        os.fchown(descriptor, 0, 0)
        with os.fdopen(descriptor, "wb", closefd=True) as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        directory_fd = os.open(str(PROXY_FILE.parent), os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return True
    except OSError:
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            PROXY_FILE.unlink()
        except OSError:
            pass
        return False


def deactivate_proxy() -> dict[str, Any]:
    """Remove only the exact bundled Manager proxy and reload only Nginx.

    This is a rollback/removal primitive. Callers must validate the ownership
    manifest and obtain explicit confirmation before invoking it.
    """
    if os.geteuid() != 0:
        raise NginxActivationError("Removing the Manager Nginx proxy requires root privileges.")
    if not _protected_directory(PROXY_FILE.parent):
        raise NginxActivationError("The Nginx configuration directory is missing or unsafe.")
    if not shutil.which(str(NGINX)):
        raise NginxActivationError("The Nginx executable is unavailable.")

    template = _read_template()
    try:
        metadata = PROXY_FILE.lstat()
    except OSError as error:
        raise NginxActivationError("The Manager Nginx proxy is missing or cannot be inspected.") from error
    if (not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != 0
            or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
            or metadata.st_size > MAX_TEMPLATE_BYTES):
        raise NginxActivationError("The installed Manager Nginx proxy is unsafe; refusing to remove it.")
    try:
        installed = PROXY_FILE.read_bytes()
    except OSError as error:
        raise NginxActivationError("The installed Manager Nginx proxy cannot be read.") from error
    if installed != template:
        raise NginxActivationError("The installed Manager Nginx proxy differs from the bundled template.")

    try:
        service_state = subprocess.run(
            ["/bin/systemctl", "is-active", "--quiet", "nginx.service"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
            close_fds=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise NginxActivationError("Could not determine whether Nginx is running.") from error
    if service_state.returncode not in {0, 3}:
        raise NginxActivationError("Nginx service state is ambiguous; refusing to remove its proxy.")

    identity = (metadata.st_dev, metadata.st_ino)
    if not _remove_if_same_inode(PROXY_FILE, identity):
        raise NginxActivationError("The Manager Nginx proxy changed during removal.")

    try:
        checked = subprocess.run(
            [str(NGINX), "-t"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
            close_fds=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        restored = _restore_proxy(template)
        detail = "proxy restored" if restored else "manual review required"
        raise NginxActivationError("Nginx configuration validation failed after removal; {}.".format(detail)) from error
    if checked.returncode != 0:
        restored = _restore_proxy(template)
        detail = "proxy restored" if restored else "manual review required"
        raise NginxActivationError("Nginx rejected the configuration without the Manager proxy; {}.".format(detail))

    reloaded = False
    if service_state.returncode == 0:
        try:
            result = subprocess.run(
                ["/bin/systemctl", "reload", "nginx.service"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
                close_fds=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            restored = _restore_proxy(template)
            detail = "proxy restored" if restored else "manual review required"
            raise NginxActivationError("Nginx reload failed after removal; {}.".format(detail)) from error
        if result.returncode != 0:
            restored = _restore_proxy(template)
            detail = "proxy restored" if restored else "manual review required"
            raise NginxActivationError("Nginx reload failed after removal; {}.".format(detail))
        reloaded = True

    return {
        "state": "proxy_removed",
        "path": str(PROXY_FILE),
        "nginx_config_test": "passed",
        "nginx_reloaded": reloaded,
        "writes_performed": True,
    }
