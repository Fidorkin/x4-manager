#!/usr/bin/env python3
"""Transactional recovery, full reinstall, and removal for X4 Manager only."""

from __future__ import annotations

import ctypes
import os
import shutil
import stat
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from core_package_validator import stage_package
from host_report import collect_report, probe_manager_api
from manager_backup import BackupError, create_backup
from nginx_activation import (
    activate_proxy,
    deactivate_proxy,
)
from ownership_manifest import MANIFEST_PATH, load_ownership_manifest
from ownership_manifest_writer import write_ownership_manifest
from service_activation import (
    WANTS_LINK,
    activate_manager_service,
    deactivate_manager_service,
)


MANAGER_ROOT = Path("/opt/x4-manager")
DATA_ROOT = Path("/var/lib/x4-manager")
UNIT_PATH = Path("/etc/systemd/system/x4-manager.service")
PROXY_PATH = Path("/etc/nginx/conf.d/x4-manager.conf")
UNIT_TEMPLATE = Path(__file__).with_name("systemd") / "x4-manager.service"
PROXY_TEMPLATE = Path(__file__).with_name("nginx") / "x4-manager.conf"
SERVICE_NAME = "x4-manager.service"
HEALTH_ATTEMPTS = 10


class LifecycleError(RuntimeError):
    """A Manager lifecycle action could not complete within its safe scope."""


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


def _protected_directory(path: Path) -> bool:
    if not path.is_absolute():
        return False
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        try:
            item = current.lstat()
        except OSError:
            return False
        if (not stat.S_ISDIR(item.st_mode) or stat.S_ISLNK(item.st_mode)
                or item.st_uid != 0 or item.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
            return False
    return True


def _assert_valid_installation(model: str) -> dict[str, Any]:
    """Re-observe the host and require the complete standard Manager scope."""
    report = collect_report(model_confirmation=model)
    manager = report.get("manager", {})
    if manager.get("state") != "installation_markers_found":
        raise LifecycleError("The Manager installation is not fully recognized; no files were changed.")
    ownership = load_ownership_manifest()
    if ownership.get("state") != "validated" or ownership.get("scope_verified") is not True:
        raise LifecycleError("The Manager ownership manifest is missing or incomplete; manual diagnosis is required.")
    if ownership.get("installation_id") is None:
        raise LifecycleError("The Manager installation identity is unavailable; manual diagnosis is required.")
    if not _protected_directory(MANAGER_ROOT.parent) or not _protected_directory(DATA_ROOT.parent):
        raise LifecycleError("The Manager parent directories are not safely protected.")
    return {"report": report, "ownership": ownership}


def _read_regular_file(path: Path, label: str, limit: int = 128 * 1024) -> bytes:
    try:
        metadata = path.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode)
                or metadata.st_uid != 0
                or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
                or metadata.st_size > limit):
            raise LifecycleError("{} is unsafe or does not match the Manager-owned file type.".format(label))
        return path.read_bytes()
    except OSError as error:
        raise LifecycleError("{} is missing or cannot be read.".format(label)) from error


def _require_current_integration_templates(new_core: Path) -> None:
    """Keep recovery/reinstall/removal from silently replacing system templates."""
    try:
        unit = (new_core / "systemd" / SERVICE_NAME).read_bytes()
        proxy = (new_core / "nginx" / "x4-manager.conf").read_bytes()
    except OSError as error:
        raise LifecycleError("The selected core package is missing its service or proxy template.") from error
    if _read_regular_file(UNIT_PATH, "Installed systemd unit") != unit:
        raise LifecycleError("The installed service template differs from this release; system integration needs manual review.")
    if _read_regular_file(PROXY_PATH, "Installed Nginx proxy") != proxy:
        raise LifecycleError("The installed proxy template differs from this release; system integration needs manual review.")


def _rename_noreplace(source: Path, destination: Path) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise LifecycleError("This Linux system has no safe no-replace rename operation.")
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    result = renameat2(-100, os.fsencode(str(source)), -100, os.fsencode(str(destination)), 1)
    if result != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number), str(destination))


def _stop_manager() -> bool:
    state = _run_systemctl("is-active", "--quiet", SERVICE_NAME)
    if state.returncode == 0:
        stopped = _run_systemctl("stop", SERVICE_NAME)
        if stopped.returncode != 0:
            raise LifecycleError("Could not stop only x4-manager.service.")
        return True
    if state.returncode == 3:
        return False
    raise LifecycleError("The state of x4-manager.service is ambiguous; no lifecycle action was started.")


def _start_manager() -> None:
    reloaded = _run_systemctl("daemon-reload")
    if reloaded.returncode != 0:
        raise LifecycleError("systemd could not reload Manager's service definition.")
    started = _run_systemctl("start", SERVICE_NAME)
    if started.returncode != 0:
        raise LifecycleError("Could not start only x4-manager.service.")
    active = _run_systemctl("is-active", "--quiet", SERVICE_NAME)
    if active.returncode != 0:
        raise LifecycleError("x4-manager.service did not become active.")
    health = {"state": "unavailable"}
    for attempt in range(HEALTH_ATTEMPTS):
        health = probe_manager_api()
        if health.get("state") == "healthy":
            return
        if attempt + 1 < HEALTH_ATTEMPTS:
            time.sleep(0.5)
    raise LifecycleError("The local Manager API did not pass its health check.")


def _restore_service_files() -> None:
    """Restore only the exact bundled Manager unit and its enablement link."""
    if not _protected_directory(UNIT_PATH.parent) or not _protected_directory(WANTS_LINK.parent):
        raise LifecycleError("The systemd unit or enablement directory is unsafe for rollback.")
    try:
        unit_content = UNIT_TEMPLATE.read_bytes()
    except OSError as error:
        raise LifecycleError("The Manager service template is unavailable for rollback.") from error
    unit_exists = UNIT_PATH.exists() or UNIT_PATH.is_symlink()
    link_exists = WANTS_LINK.exists() or WANTS_LINK.is_symlink()
    if unit_exists:
        if _read_regular_file(UNIT_PATH, "Installed systemd unit") != unit_content:
            raise LifecycleError("An unexpected service unit blocks rollback.")
    else:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(str(UNIT_PATH), flags, 0o644)
        except OSError as error:
            raise LifecycleError("Could not restore the Manager service unit.") from error
        with os.fdopen(descriptor, "wb", closefd=True) as output:
            os.fchmod(output.fileno(), 0o644)
            os.fchown(output.fileno(), 0, 0)
            output.write(unit_content)
            output.flush()
            os.fsync(output.fileno())
    if link_exists:
        try:
            valid_link = WANTS_LINK.is_symlink() and os.readlink(str(WANTS_LINK)) == "../x4-manager.service"
        except OSError:
            valid_link = False
        if not valid_link:
            raise LifecycleError("An unexpected service enablement path blocks rollback.")
    else:
        try:
            os.symlink("../x4-manager.service", str(WANTS_LINK))
            os.chown(str(WANTS_LINK), 0, 0, follow_symlinks=False)
        except OSError as error:
            raise LifecycleError("Could not restore the Manager enablement link.") from error
    if _run_systemctl("daemon-reload").returncode != 0:
        raise LifecycleError("systemd could not reload the restored Manager unit.")


def _restore_runtime_after_removal(start_service: bool) -> None:
    _restore_service_files()
    if start_service:
        _start_manager()
    if not PROXY_PATH.exists() and not PROXY_PATH.is_symlink():
        activate_proxy()
    else:
        try:
            expected_proxy = PROXY_TEMPLATE.read_bytes()
        except OSError as error:
            raise LifecycleError("The Nginx proxy template is unavailable for rollback.") from error
        if _read_regular_file(PROXY_PATH, "Installed Nginx proxy") != expected_proxy:
            raise LifecycleError("An unexpected Nginx proxy path blocks rollback.")


def _safe_tree(path: Path) -> tuple[int, int]:
    """Reject special files and nested mounts before moving or deleting a root."""
    try:
        root_info = path.lstat()
    except OSError as error:
        raise LifecycleError("Manager-owned directory cannot be inspected: {}".format(path)) from error
    if (not stat.S_ISDIR(root_info.st_mode) or stat.S_ISLNK(root_info.st_mode)
            or root_info.st_uid != 0 or root_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
        raise LifecycleError("Manager-owned directory is not a protected root-owned directory: {}".format(path))
    root_device = root_info.st_dev
    for current_root, dirnames, filenames in os.walk(str(path), followlinks=False):
        current = Path(current_root)
        for name in list(dirnames):
            child = current / name
            info = child.lstat()
            if stat.S_ISLNK(info.st_mode):
                dirnames.remove(name)
                continue
            if not stat.S_ISDIR(info.st_mode) or info.st_dev != root_device:
                raise LifecycleError("Manager-owned directory contains a mount or unsupported entry: {}".format(child))
        for name in filenames:
            child = current / name
            info = child.lstat()
            if (info.st_dev != root_device
                    or not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode))):
                raise LifecycleError("Manager-owned directory contains a mount or unsupported entry: {}".format(child))
    return root_info.st_dev, root_info.st_ino


def _remove_tree(path: Path) -> None:
    _safe_tree(path)
    shutil.rmtree(str(path))
    if path.exists() or path.is_symlink():
        raise LifecycleError("Manager-owned directory remains after removal: {}".format(path))


def _quarantine_path(parent: Path, label: str) -> Path:
    return parent / (".x4-manager-{}-{}".format(label, uuid.uuid4().hex))


def _create_backup() -> dict[str, Any]:
    try:
        return create_backup()
    except (OSError, BackupError) as error:
        raise LifecycleError("The Manager backup could not be created and verified: {}".format(error)) from error


def _cleanup_stage(path: Optional[Path]) -> None:
    if path is not None and (path.exists() or path.is_symlink()):
        _remove_tree(path)


def _restore_existing_installation(old_app: Path, old_data: Path,
                                  new_app: Optional[Path] = None,
                                  new_data: Optional[Path] = None,
                                  restart_service: bool = True) -> None:
    """Restore the previous directories and service after a failed reinstall."""
    errors = []
    try:
        active = _run_systemctl("is-active", "--quiet", SERVICE_NAME)
        if active.returncode == 0:
            stopped = _run_systemctl("stop", SERVICE_NAME)
            if stopped.returncode != 0:
                raise LifecycleError("could not stop the new Manager service")
        elif active.returncode != 3:
            raise LifecycleError("the new Manager service state is ambiguous")
    except (OSError, subprocess.SubprocessError):
        errors.append("could not stop the new Manager service")
    except LifecycleError as error:
        errors.append(str(error))
    if errors:
        raise LifecycleError("Rollback needs manual review: " + "; ".join(errors))
    for path in (new_app, new_data):
        if path is not None and (path.exists() or path.is_symlink()):
            try:
                _remove_tree(path)
            except (OSError, LifecycleError) as error:
                errors.append("could not remove incomplete path {}: {}".format(path, error))
    try:
        if old_app.exists() or old_app.is_symlink():
            _rename_noreplace(old_app, MANAGER_ROOT)
        if old_data.exists() or old_data.is_symlink():
            _rename_noreplace(old_data, DATA_ROOT)
        if restart_service:
            _start_manager()
        else:
            if _run_systemctl("daemon-reload").returncode != 0:
                raise LifecycleError("systemd could not reload the restored Manager unit.")
    except (OSError, LifecycleError) as error:
        errors.append("could not restore the previous Manager service: {}".format(error))
    if errors:
        raise LifecycleError("Rollback needs manual review: " + "; ".join(errors))


def recover_core(archive: Path, model: str) -> dict[str, Any]:
    """Replace only core files; keep Manager data and installed add-ons in place."""
    if os.geteuid() != 0:
        raise LifecycleError("Core recovery requires root privileges.")
    _assert_valid_installation(model)
    staged = stage_package(archive)
    stage_root = Path(staged["path"])
    old_core = MANAGER_ROOT / "core"
    new_core = stage_root / "core"
    quarantine = _quarantine_path(MANAGER_ROOT.parent, "core-backup")
    installed = False
    was_active = False
    moved_old_core = False
    try:
        _require_current_integration_templates(new_core)
        _safe_tree(MANAGER_ROOT)
        _safe_tree(DATA_ROOT)
        old_identity = _safe_tree(old_core)
        was_active = _stop_manager()
        backup = _create_backup()
        current = old_core.lstat()
        if (current.st_dev, current.st_ino) != old_identity:
            raise LifecycleError("The Manager core changed after backup; recovery was cancelled.")
        _rename_noreplace(old_core, quarantine)
        moved_old_core = True
        try:
            _rename_noreplace(new_core, old_core)
            installed = True
            _start_manager()
        except BaseException as error:
            failed_core = _quarantine_path(MANAGER_ROOT, "failed-core") if installed else None
            try:
                _stop_manager()
                if installed and failed_core is not None:
                    _rename_noreplace(old_core, failed_core)
                _rename_noreplace(quarantine, old_core)
                if failed_core is not None and (failed_core.exists() or failed_core.is_symlink()):
                    _remove_tree(failed_core)
                if was_active:
                    _start_manager()
            except BaseException as rollback_error:
                raise LifecycleError("Core recovery failed and rollback needs manual review: {}".format(rollback_error)) from error
            raise LifecycleError("Core recovery failed; the previous Manager core was restored: {}".format(error)) from error
        retained_old_core = False
        try:
            _remove_tree(quarantine)
        except (OSError, LifecycleError):
            # The replacement is healthy. Keep the prior core quarantined for
            # manual cleanup instead of reporting that recovery itself failed.
            retained_old_core = True
        _cleanup_stage(stage_root)
        return {
            "state": "core_recovery_completed",
            "mode": "core_recovery",
            "backup": backup,
            "core_version": staged.get("core_version"),
            "previous_core_quarantine": str(quarantine) if retained_old_core else None,
            "preserved": ["Manager data", "modules", "extensions", "printer configuration", "firmware", "Klipper", "Moonraker"],
            "writes_performed": True,
        }
    except BaseException:
        if not moved_old_core and was_active:
            try:
                _start_manager()
            except BaseException:
                pass
        if stage_root.exists() or stage_root.is_symlink():
            try:
                _cleanup_stage(stage_root)
            except BaseException:
                pass
        raise


def full_reinstall(archive: Path, model: str) -> dict[str, Any]:
    """Back up, replace the complete Manager core/data tree, then health-check."""
    if os.geteuid() != 0:
        raise LifecycleError("Full reinstall requires root privileges.")
    _assert_valid_installation(model)
    staged = stage_package(archive)
    stage_root = Path(staged["path"])
    old_app = _quarantine_path(MANAGER_ROOT.parent, "old-app")
    old_data = _quarantine_path(DATA_ROOT.parent, "old-data")
    new_app: Optional[Path] = None
    new_data: Optional[Path] = None
    backup: Optional[dict[str, Any]] = None
    was_active = False
    try:
        _require_current_integration_templates(stage_root / "core")
        app_identity = _safe_tree(MANAGER_ROOT)
        data_identity = _safe_tree(DATA_ROOT)
        was_active = _stop_manager()
        backup = _create_backup()
        if _safe_tree(MANAGER_ROOT) != app_identity or _safe_tree(DATA_ROOT) != data_identity:
            raise LifecycleError("Manager-owned files changed after backup; reinstall was cancelled.")
        _rename_noreplace(MANAGER_ROOT, old_app)
        try:
            _rename_noreplace(DATA_ROOT, old_data)
            _rename_noreplace(stage_root, MANAGER_ROOT)
            new_app = MANAGER_ROOT
            os.mkdir(str(DATA_ROOT), 0o755)
            new_data = DATA_ROOT
            os.chown(str(DATA_ROOT), 0, 0)
            os.chmod(str(DATA_ROOT), 0o755)
            _start_manager()
            manifest = write_ownership_manifest()
            if manifest.get("state") != "manifest_created":
                raise LifecycleError("The new Manager ownership manifest was not created.")
        except BaseException as error:
            try:
                if new_app is not None:
                    new_app = MANAGER_ROOT
                if new_data is not None:
                    new_data = DATA_ROOT
                _restore_existing_installation(
                    old_app, old_data, new_app, new_data, restart_service=was_active
                )
            except BaseException as rollback_error:
                raise LifecycleError("Full reinstall failed; rollback needs manual review: {}".format(rollback_error)) from error
            raise LifecycleError("Full reinstall failed; the previous installation was restored: {}".format(error)) from error
        _remove_tree(old_app)
        _remove_tree(old_data)
        return {
            "state": "full_reinstall_completed",
            "mode": "full_reinstall",
            "backup": backup,
            "core_version": staged.get("core_version"),
            "modules_installed": False,
            "extensions_installed": False,
            "writes_performed": True,
        }
    except BaseException:
        if not (old_app.exists() or old_data.exists()) and was_active:
            try:
                _start_manager()
            except BaseException:
                pass
        if stage_root.exists() or stage_root.is_symlink():
            try:
                _cleanup_stage(stage_root)
            except BaseException:
                pass
        raise


def remove_manager(model: str, create_backup: bool) -> dict[str, Any]:
    """Remove only a recognized Manager installation and its dedicated integrations."""
    if os.geteuid() != 0:
        raise LifecycleError("Removing X4 Manager requires root privileges.")
    _assert_valid_installation(model)
    _require_current_integration_templates(MANAGER_ROOT / "core")
    app_identity = _safe_tree(MANAGER_ROOT)
    data_identity = _safe_tree(DATA_ROOT)
    app_quarantine = _quarantine_path(MANAGER_ROOT.parent, "removed-app")
    data_quarantine = _quarantine_path(DATA_ROOT.parent, "removed-data")
    backup: Optional[dict[str, Any]] = None
    proxy_removed = False
    service_removed = False
    moved_app = False
    moved_data = False
    was_active = _stop_manager()
    try:
        if create_backup:
            backup = _create_backup()
        if _safe_tree(MANAGER_ROOT) != app_identity or _safe_tree(DATA_ROOT) != data_identity:
            raise LifecycleError("Manager-owned files changed before removal; removal was cancelled.")
        _rename_noreplace(MANAGER_ROOT, app_quarantine)
        moved_app = True
        _rename_noreplace(DATA_ROOT, data_quarantine)
        moved_data = True
        deactivate_proxy()
        proxy_removed = True
        deactivate_manager_service()
        service_removed = True
    except BaseException as error:
        try:
            if moved_app and app_quarantine.exists():
                _rename_noreplace(app_quarantine, MANAGER_ROOT)
            if moved_data and data_quarantine.exists():
                _rename_noreplace(data_quarantine, DATA_ROOT)
            changed = moved_app or moved_data or proxy_removed or service_removed
            if changed:
                _restore_runtime_after_removal(start_service=was_active)
            elif was_active:
                _start_manager()
        except BaseException as rollback_error:
            raise LifecycleError("Removal failed and rollback needs manual review: {}".format(rollback_error)) from error
        raise LifecycleError("Removal failed; the previous Manager was restored: {}".format(error)) from error

    cleanup_errors = []
    for path in (app_quarantine, data_quarantine):
        try:
            _remove_tree(path)
        except (OSError, LifecycleError) as error:
            cleanup_errors.append("{}: {}".format(path, error))
    if cleanup_errors:
        raise LifecycleError("Manager service and proxy were removed, but owned data remains in quarantine: " + "; ".join(cleanup_errors))
    return {
        "state": "manager_removed",
        "mode": "remove",
        "backup": backup,
        "backup_skipped": not create_backup,
        "printer_services_changed": False,
        "printer_firmware_changed": False,
        "printer_configuration_changed": False,
        "writes_performed": True,
    }
