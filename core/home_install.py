"""Install and run X4 Manager as mks in /home/mks/x4-manager."""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import stat
import subprocess
import sys
from pathlib import Path

from api_server import LOOPBACK, validate_listen_address
from core_package_validator import stage_user_package
from test_install_executor import TestInstallError, _rename_directory_noreplace


WORKSPACE = Path("/home/mks/x4-manager")
APP_DIRECTORY = "app"
DEFAULT_PORT = 8088


SERVICE_NAME = "x4-manager-home.service"
SERVICE_PATH = Path("/etc/systemd/system") / SERVICE_NAME
SERVICE_UNIT = """[Unit]
Description=X4 Manager on the local network
Wants=network-online.target
After=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
User=mks
WorkingDirectory=/home/mks/x4-manager
ExecStart=/usr/bin/python3 -B /home/mks/x4-manager/app/core/home_install.py start
Restart=on-failure
RestartSec=10s

[Install]
WantedBy=multi-user.target
"""


def _enable_autostart(workspace: Path) -> None:
    if not (workspace / APP_DIRECTORY / "core" / "home_install.py").is_file():
        raise ValueError("Сначала установите X4 Manager.")
    if SERVICE_PATH.is_symlink():
        raise ValueError("Файл службы X4 Manager является символической ссылкой.")
    if SERVICE_PATH.exists():
        if not SERVICE_PATH.is_file() or SERVICE_PATH.read_text(encoding="utf-8") != SERVICE_UNIT:
            raise ValueError("Уже существует другая конфигурация службы X4 Manager.")
    else:
        subprocess.run(["sudo", "tee", str(SERVICE_PATH)], input=SERVICE_UNIT,
                       text=True, stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["sudo", "systemctl", "daemon-reload"], check=True)
    subprocess.run(["sudo", "systemctl", "enable", SERVICE_NAME], check=True)
    subprocess.run(["sudo", "systemctl", "restart", SERVICE_NAME], check=True)
    print("Автозапуск X4 Manager включён. Адрес службы можно посмотреть командой:")
    print("journalctl -u {} -n 10 --no-pager".format(SERVICE_NAME))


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


def _lan_address() -> str:
    try:
        # Select the source address of the default route without sending packets.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            return validate_listen_address(probe.getsockname()[0])
    except (OSError, ValueError):
        pass
    try:
        output = subprocess.check_output(["hostname", "-I"], text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        output = ""
    addresses = set()
    for candidate in output.split():
        try:
            address = validate_listen_address(candidate)
        except ValueError:
            continue
        if address != LOOPBACK:
            addresses.add(address)
    if len(addresses) == 1:
        return addresses.pop()
    raise ValueError("Не удалось выбрать локальный IP. Узнайте его командой hostname -I "
                     "и укажите при запуске --host IP.")

def _start(workspace: Path, port: int, host: str) -> None:
    script = workspace / APP_DIRECTORY / "core" / "api_server.py"
    if not script.is_file():
        raise ValueError("Сначала установите X4 Manager.")
    print("Для остановки X4 Manager нажмите Ctrl+C.", flush=True)
    os.chdir(str(script.parent))
    os.execv(sys.executable, [sys.executable, "-B", str(script), "--host", host, "--port", str(port)])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install")
    install.add_argument("archive", type=Path)
    install.add_argument("--autostart", action="store_true", help="включить системную службу через sudo")
    actions.add_parser("enable-autostart", help="включить автозапуск установленного Manager")
    start = actions.add_parser("start")
    start.add_argument("--port", type=int, default=DEFAULT_PORT)
    address = start.add_mutually_exclusive_group()
    address.add_argument("--host", help="локальный IPv4-адрес принтера")
    address.add_argument("--loopback", action="store_true", help="разрешить только доступ через SSH-туннель")
    args = parser.parse_args()
    try:
        workspace = _workspace()
        if args.action == "install":
            _install(args.archive, workspace)
            if args.autostart:
                _enable_autostart(workspace)
        elif args.action == "enable-autostart":
            _enable_autostart(workspace)
        else:
            if not 1 <= args.port <= 65535:
                raise ValueError("Номер порта должен быть между 1 и 65535.")
            host = LOOPBACK if args.loopback else args.host
            host = validate_listen_address(host) if host else _lan_address()
            _start(workspace, args.port, host)
    except (OSError, ValueError, TestInstallError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
