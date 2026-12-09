#!/usr/bin/env python3
"""Explicit, unverified clean test installer for the X4 Manager core."""

from __future__ import annotations

import ctypes
import os
import shutil
import stat
from pathlib import Path
from typing import Any, Callable, Optional

from console_progress import report_step
from core_package_validator import stage_package
from host_report import collect_report
from install_preflight import collect_install_preflight
from nginx_activation import NginxActivationError, activate_proxy, deactivate_proxy
from ownership_manifest_writer import write_ownership_manifest
from service_activation import (
    ServiceActivationError,
    activate_manager_service,
    deactivate_manager_service,
)
from test_install_confirmation import evaluate_test_install_confirmations


MANAGER_ROOT = Path("/opt/x4-manager")
DATA_ROOT = Path("/var/lib/x4-manager")
UNIT_PATH = Path("/etc/systemd/system/x4-manager.service")
PROXY_PATH = Path("/etc/nginx/conf.d/x4-manager.conf")
FINAL_CONFIRMATION = "INSTALL X4 MANAGER CORE"


class TestInstallError(RuntimeError):
    """The guarded test installation could not be completed safely."""


def _path_exists(path: Path) -> bool:
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def _show_progress(callback: Optional[Callable[[str, str], None]],
                   state: str, label: str) -> None:
    (callback or report_step)(state, label)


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
        if (not stat.S_ISDIR(item.st_mode)
                or item.st_uid != 0
                or item.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
            return False
    return True


def _assert_clean_targets() -> None:
    if not _protected_directory(Path("/opt")):
        raise TestInstallError("/opt is missing or not protected for root installation.")
    if not _protected_directory(Path("/var/lib")):
        raise TestInstallError("/var/lib is missing or not protected for root installation.")
    conflicts = [str(path) for path in (MANAGER_ROOT, DATA_ROOT, UNIT_PATH, PROXY_PATH)
                 if _path_exists(path)]
    if conflicts:
        raise TestInstallError(
            "A Manager install target already exists; no files were changed: "
            + ", ".join(conflicts)
        )


def _rename_directory_noreplace(source: Path, destination: Path) -> None:
    """Atomically publish the staged directory without replacing any target."""
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise TestInstallError("This Linux system has no safe no-replace directory rename.")
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    result = renameat2(
        -100, os.fsencode(str(source)), -100, os.fsencode(str(destination)), 1
    )
    if result != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number), str(destination))


def _tree_signature(root: Path) -> dict[str, tuple[str, int, int, int, int]]:
    """Record a root-owned regular-file/directory tree without following links."""
    result: dict[str, tuple[str, int, int, int, int]] = {}

    def walk(directory: Path, relative: str) -> None:
        entries = sorted(os.scandir(str(directory)), key=lambda entry: entry.name)
        for entry in entries:
            child_relative = entry.name if not relative else relative + "/" + entry.name
            metadata = entry.stat(follow_symlinks=False)
            if metadata.st_uid != 0 or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                raise TestInstallError("Installed core tree contains an unprotected path.")
            if stat.S_ISDIR(metadata.st_mode):
                kind = "directory"
                result[child_relative] = (
                    kind, metadata.st_dev, metadata.st_ino, metadata.st_size,
                    getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
                )
                walk(Path(entry.path), child_relative)
            elif stat.S_ISREG(metadata.st_mode):
                result[child_relative] = (
                    "file", metadata.st_dev, metadata.st_ino, metadata.st_size,
                    getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
                )
            else:
                raise TestInstallError("Installed core tree contains a link or special file.")

    metadata = root.lstat()
    if (not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode)
            or metadata.st_uid != 0 or metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
        raise TestInstallError("Installed core directory is missing or unsafe.")
    walk(root, "")
    return result


def _remove_tree_if_unchanged(root: Path,
                              expected: dict[str, tuple[str, int, int, int, int]]) -> bool:
    try:
        if _tree_signature(root) != expected:
            return False
        shutil.rmtree(str(root))
        return not _path_exists(root)
    except (OSError, TestInstallError):
        return False


def _remove_empty_dir_if_same(path: Path, identity: tuple[int, int]) -> bool:
    try:
        current = path.lstat()
        if (not stat.S_ISDIR(current.st_mode) or stat.S_ISLNK(current.st_mode)
                or (current.st_dev, current.st_ino) != identity):
            return False
        path.rmdir()
        return True
    except OSError:
        return False


def execute_test_install(
        archive: Path,
        model: str,
        confirmed_linux_release: str,
        confirmed_architecture: str,
        accept_unverified_risk: bool,
        typed_confirmation: str,
        final_confirmation: str,
        progress: Optional[Callable[[str, str], None]] = None) -> dict[str, Any]:
    """Install only the Manager core after fresh host and package checks.

    This development path is restricted to a clean host and a planned,
    unverified target. It makes no compatibility claim and installs no
    modules, extensions, printer firmware, or printer configuration.
    """
    if os.geteuid() != 0:
        raise TestInstallError("Run the test installer with sudo/root privileges.")
    if model not in {"x4-pro", "x4-plus"}:
        raise TestInstallError("The physical printer model must be selected manually.")
    if final_confirmation != FINAL_CONFIRMATION:
        raise TestInstallError("Final installation confirmation did not match.")

    _show_progress(progress, "start", "Повторно проверяю пакет и состояние принтера")
    preflight = collect_install_preflight(archive, model)
    if preflight.get("state") != "ready_for_manual_confirmation":
        details = ", ".join(preflight.get("reasons", []))
        package_error = preflight.get("package_error")
        if package_error:
            details = (details + "; " if details else "") + package_error
        raise TestInstallError("Fresh install preflight is blocked: " + details)
    _show_progress(progress, "done", "Пакет и состояние принтера проверены")
    package = preflight.get("package", {})
    if package.get("installation_supported") is not False:
        raise TestInstallError("This path accepts only the explicitly unverified development payload.")

    report = collect_report(model_confirmation=model)
    confirmations = evaluate_test_install_confirmations(
        report,
        confirmed_model=model,
        confirmed_linux_release=confirmed_linux_release,
        confirmed_architecture=confirmed_architecture,
        accept_unverified_risk=accept_unverified_risk,
        typed_confirmation=typed_confirmation,
    )
    if confirmations.get("state") != "confirmations_validated":
        raise TestInstallError(
            "Host confirmation failed: " + ", ".join(confirmations.get("reasons", []))
        )

    _assert_clean_targets()

    staged: Optional[Path] = None
    app_identity: Optional[tuple[int, int]] = None
    app_snapshot: Optional[dict[str, tuple[str, int, int, int, int]]] = None
    app_published = False
    data_identity: Optional[tuple[int, int]] = None
    data_created = False
    service_started = False
    proxy_added = False
    rollback_errors: list[str] = []
    try:
        _show_progress(progress, "start", "Проверяю контрольные суммы и подготавливаю файлы ядра")
        stage = stage_package(archive)
        _show_progress(progress, "done", "Файлы ядра подготовлены во временном каталоге")
        staged = Path(stage["path"])
        if staged.parent != Path("/opt") or not _path_exists(staged):
            raise TestInstallError("The validated package did not stage under /opt.")
        if _path_exists(MANAGER_ROOT):
            raise TestInstallError("The Manager destination appeared during staging.")
        _rename_directory_noreplace(staged, MANAGER_ROOT)
        staged = None
        app_published = True
        app_metadata = MANAGER_ROOT.lstat()
        app_identity = (app_metadata.st_dev, app_metadata.st_ino)
        app_snapshot = _tree_signature(MANAGER_ROOT)

        _show_progress(progress, "start", "Создаю каталог данных X4 Manager")
        os.mkdir(str(DATA_ROOT), 0o755)
        data_created = True
        initial_data = DATA_ROOT.lstat()
        data_identity = (initial_data.st_dev, initial_data.st_ino)
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        directory_flags |= getattr(os, "O_NOFOLLOW", 0)
        data_descriptor = os.open(str(DATA_ROOT), directory_flags)
        try:
            os.fchown(data_descriptor, 0, 0)
            os.fchmod(data_descriptor, 0o755)
            data_metadata = os.fstat(data_descriptor)
            if (data_metadata.st_dev, data_metadata.st_ino) != data_identity:
                raise TestInstallError("Manager data path changed while it was opened.")
        finally:
            os.close(data_descriptor)
        current_data = DATA_ROOT.lstat()
        if (not stat.S_ISDIR(current_data.st_mode)
                or (current_data.st_dev, current_data.st_ino) != data_identity):
            raise TestInstallError("Manager data path changed while it was being created.")

        _show_progress(progress, "done", "Каталог данных создан")
        _show_progress(progress, "start", "Устанавливаю и запускаю службу X4 Manager")
        service = activate_manager_service()
        service_started = service.get("state") == "service_active"
        _show_progress(progress, "done", "Служба X4 Manager запущена и проверена")
        _show_progress(progress, "start", "Настраиваю Nginx и проверяю его конфигурацию")
        proxy = activate_proxy()
        proxy_added = proxy.get("state") == "proxy_activated"
        _show_progress(progress, "done", "Nginx настроен и перезагружен")
        _show_progress(progress, "start", "Записываю манифест файлов X4 Manager")
        manifest = write_ownership_manifest()
        _show_progress(progress, "done", "Манифест установки записан")

        return {
            "state": "test_install_completed",
            "mode": "test_install",
            "core_version": package.get("core_version"),
            "source_revision": package.get("source_revision"),
            "printer_model": model,
            "compatibility_status": "planned_not_verified",
            "service": service,
            "proxy": proxy,
            "ownership_manifest": manifest,
            "modules_installed": False,
            "extensions_installed": False,
            "printer_firmware_changed": False,
            "printer_configuration_changed": False,
            "writes_performed": True,
        }
    except BaseException as error:
        # Roll back only paths this invocation created, and retain the payload
        # whenever a service or proxy could not be safely deactivated.
        if proxy_added:
            try:
                deactivate_proxy()
                proxy_added = False
            except (OSError, NginxActivationError) as rollback_error:
                rollback_errors.append("proxy: {}".format(rollback_error))
        if service_started:
            try:
                deactivate_manager_service()
                service_started = False
            except (OSError, ServiceActivationError) as rollback_error:
                rollback_errors.append("service: {}".format(rollback_error))
        if not rollback_errors and app_published:
            if app_identity is None or app_snapshot is None:
                rollback_errors.append("application tree identity is incomplete; retained for manual review")
            else:
                try:
                    current = MANAGER_ROOT.lstat()
                    if (current.st_dev, current.st_ino) != app_identity:
                        raise TestInstallError("Manager directory identity changed during rollback.")
                    if not _remove_tree_if_unchanged(MANAGER_ROOT, app_snapshot):
                        rollback_errors.append("application tree changed; retained for manual review")
                except (OSError, TestInstallError) as rollback_error:
                    rollback_errors.append("application tree: {}".format(rollback_error))
        if not rollback_errors and data_created:
            if data_identity is None:
                rollback_errors.append("data directory identity is incomplete; retained for manual review")
            elif not _remove_empty_dir_if_same(DATA_ROOT, data_identity):
                rollback_errors.append("data directory is not empty or changed; retained")
        if staged is not None and _path_exists(staged):
            try:
                shutil.rmtree(str(staged))
            except OSError as rollback_error:
                rollback_errors.append("staging directory: {}".format(rollback_error))
        if rollback_errors:
            raise TestInstallError(
                "{} Rollback needs manual review: {}".format(error, "; ".join(rollback_errors))
            ) from error
        raise TestInstallError(
            "{} The changes made by this attempt were rolled back.".format(error)
        ) from error
