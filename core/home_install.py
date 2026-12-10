"""Install and run X4 Manager as mks in /home/mks/x4-manager."""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
from pathlib import Path

from core_package_validator import PackageValidationError, stage_user_package
from test_install_executor import TestInstallError, _rename_directory_noreplace


WORKSPACE = Path("/home/mks/x4-manager")
APP_DIRECTORY = "app"
DEFAULT_PORT = 8088


def _workspace() -> Path:
    if os.geteuid() == 0:
        raise ValueError("Запустите команду от пользователя mks без sudo.")
    if WORKSPACE.resolve() != WORKSPACE:
        raise ValueError("Папка X4 Manager и её родительские папки должны быть обычными каталогами.")
    info = WORKSPACE.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
        raise ValueError("Папка X4 Manager должна принадлежать текущему пользователю.")
    return WORKSPACE


def _install(archive: Path, workspace: Path) -> None:
    if workspace not in archive.resolve().parents:
        raise ValueError("Перенесите архив ядра и файл .sha256 в папку X4 Manager.")
    destination = workspace / APP_DIRECTORY
    if destination.exists() or destination.is_symlink():
        raise ValueError("Папка app уже существует. Текущая установка сохранена.")
    staged = Path(stage_user_package(archive, workspace)["path"])
    try:
        _rename_directory_noreplace(staged, destination)
    except BaseException:
        shutil.rmtree(str(staged))
        raise
    print("X4 Manager установлен в {}".format(destination))


def _start(workspace: Path, port: int) -> None:
    script = workspace / APP_DIRECTORY / "core" / "api_server.py"
    if not script.is_file():
        raise ValueError("Сначала установите X4 Manager.")
    print("Запуск X4 Manager на 127.0.0.1:{}. Для остановки нажмите Ctrl+C.".format(port),
          flush=True)
    os.chdir(str(script.parent))
    os.execv(sys.executable, [sys.executable, "-B", str(script), "--port", str(port)])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install")
    install.add_argument("archive", type=Path)
    start = actions.add_parser("start")
    start.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    try:
        workspace = _workspace()
        if args.action == "install":
            _install(args.archive, workspace)
        else:
            if not 1 <= args.port <= 65535:
                raise ValueError("Номер порта должен быть между 1 и 65535.")
            _start(workspace, args.port)
    except (OSError, ValueError, PackageValidationError, TestInstallError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
