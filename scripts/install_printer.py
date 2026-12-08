#!/usr/bin/env python3
"""Fresh, explicit X4 Manager installation for Debian 12+ printer hosts."""
import argparse
import ast
import json
import os
import platform
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[1]
TARGET = Path("/opt/x4-manager")
UNIT = Path("/etc/systemd/system/x4-manager.service")
SERVICE = "x4-manager.service"
PORT = 8081
SERVICE_USER = "mks"
SOURCE_PARTS = ("app.py", "modules", "templates", "static", "scripts")


class InstallError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise InstallError(message)


def output(args, cwd=None):
    try:
        return subprocess.check_output(args, cwd=cwd, text=True, stderr=subprocess.STDOUT).strip()
    except subprocess.CalledProcessError as exc:
        raise InstallError("{} failed: {}".format(" ".join(args), exc.output.strip())) from exc


def run(args, cwd=None, timeout=None):
    try:
        subprocess.run(args, cwd=cwd, check=True, timeout=timeout)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise InstallError("{} failed".format(" ".join(args))) from exc


def app_version():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    values = [node.value.value for node in tree.body
              if isinstance(node, ast.Assign)
              and isinstance(node.value, ast.Constant)
              and any(isinstance(target, ast.Name) and target.id == "VERSION"
                      for target in node.targets)]
    require(len(values) == 1, "Cannot identify Manager version")
    parts = values[0].split(".")
    require(len(parts) == 3 and all(part.isdigit() for part in parts), "Invalid Manager version")
    return values[0]


def verify_checkout(expected_commit):
    require(len(expected_commit) == 40
            and all(char in "0123456789abcdef" for char in expected_commit),
            "Expected commit must be a 40-character lowercase Git SHA")
    actual = output(["git", "rev-parse", "--verify", "HEAD^{commit}"], cwd=ROOT)
    require(actual == expected_commit, "Checkout does not match the commit supplied by X4 Admin")
    remote = output(["git", "remote", "get-url", "origin"], cwd=ROOT)
    parsed = urlsplit(remote)
    require(parsed.scheme == "https" and parsed.hostname == "github.com"
            and parsed.path.rstrip("/").lower() in ("/fidorkin/x4-manager",
                                                     "/fidorkin/x4-manager.git"),
            "Checkout origin must be https://github.com/Fidorkin/x4-manager")
    status = output(["git", "status", "--porcelain", "--untracked-files=all"], cwd=ROOT)
    require(not status, "Checkout has local changes; use a clean pinned checkout")
    for name in SOURCE_PARTS:
        path = ROOT / name
        require(path.exists() and not path.is_symlink(),
                "Required source component missing: " + name)
        children = path.rglob("*") if path.is_dir() else (path,)
        for child in children:
            require(not child.is_symlink(),
                    "Source symlinks are not allowed: " + str(child.relative_to(ROOT)))
    return actual


def supported_host():
    require(platform.system() == "Linux", "Run this installer on the printer, not on Windows")
    os_release = platform.freedesktop_os_release()
    ids = {os_release.get("ID", "").lower(), *os_release.get("ID_LIKE", "").lower().split()}
    version = os_release.get("VERSION_ID", "").split(".")[0]
    require("debian" in ids or "armbian" in ids, "This installer supports Debian-based X4 printer systems")
    require(version.isdigit() and int(version) >= 12,
            "Debian 12 or newer is required; upgrade the printer OS first")
    require(sys.version_info >= (3, 11), "Python 3.11 or newer is required; upgrade the printer OS first")
    require(shutil.which("systemctl") is not None, "systemd is required")
    require(shutil.which("apt-get") is not None, "apt-get is required")
    try:
        user = pwd.getpwnam(SERVICE_USER)
    except KeyError as exc:
        raise InstallError("The printer account 'mks' was not found") from exc
    require(user.pw_uid != 0, "The service account 'mks' must be non-root")
    require(not TARGET.exists() and not TARGET.is_symlink(),
            "/opt/x4-manager already exists; this clean installer will not overwrite it")
    require(not UNIT.exists() and not UNIT.is_symlink(),
            "x4-manager.service already exists; this clean installer will not overwrite it")
    require(not UNIT.with_name(".x4-manager.service.new").exists(),
            "A previous installer unit file is present; inspect it before continuing")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("0.0.0.0", PORT))
    except OSError as exc:
        raise InstallError("TCP port 8081 is already in use") from exc
    return user


def install_os_packages():
    run(["apt-get", "update"], timeout=900)
    run(["apt-get", "install", "-y", "python3-venv", "python3-pip",
         "python3-dev", "build-essential"], timeout=900)


def copy_source(destination):
    destination.chmod(0o755)
    for name in SOURCE_PARTS:
        source = ROOT / name
        target = destination / name
        if source.is_dir():
            shutil.copytree(source, target, symlinks=False)
        else:
            shutil.copy2(source, target)
    for path in destination.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    (destination / "config").mkdir(mode=0o700)


def install_python(destination):
    run([sys.executable, "-m", "venv", str(destination / "venv")], timeout=180)
    python = destination / "venv" / "bin" / "python"
    run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
         "--no-input", "Flask>=3,<4", "psutil>=5,<8", "gunicorn>=23,<24"], timeout=1200)
    run([str(python), "-m", "compileall", "-q", "app.py", "modules"], cwd=destination, timeout=120)
    run([str(python), "-c", "import flask, psutil, gunicorn; from app import app; print(app.name)"],
        cwd=destination, timeout=60)


def service_text():
    return """[Unit]
Description=X4 Manager LAN interface
After=network.target

[Service]
Type=simple
User=mks
Group=mks
WorkingDirectory=/opt/x4-manager
Environment=X4_AUTH_ENABLED=0
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/x4-manager/venv/bin/gunicorn --workers 1 --bind 0.0.0.0:8081 --access-logfile - --error-logfile - app:app
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ReadWritePaths=/opt/x4-manager/config
TimeoutStopSec=20

[Install]
WantedBy=multi-user.target
"""


def write_unit(text):
    temporary = UNIT.with_name(".x4-manager.service.new")
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, UNIT)


def healthy(version):
    opener = build_opener(ProxyHandler({}))
    for _ in range(30):
        try:
            with opener.open(Request("http://127.0.0.1:{}/api/system".format(PORT)), timeout=3) as response:
                data = json.loads(response.read(1024 * 1024 + 1))
            if data.get("version") == version:
                return True
        except (OSError, ValueError):
            pass
        time.sleep(1)
    return False


def remove_installation(target_installed, unit_installed):
    UNIT.with_name(".x4-manager.service.new").unlink(missing_ok=True)
    if unit_installed:
        subprocess.run(["systemctl", "disable", "--now", SERVICE], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        UNIT.unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if target_installed and TARGET.exists():
        shutil.rmtree(TARGET)


def install(expected_commit):
    require(os.geteuid() == 0, "Run this installer with sudo")
    verify_checkout(expected_commit)
    user = supported_host()
    version = app_version()
    print("Preparing X4 Manager {} for {} (Debian 12+, Python 3.11+)".format(version, SERVICE_USER))
    print("This installs /opt/x4-manager and x4-manager.service; it does not change Klipper, Nginx, or printer configuration.")
    install_os_packages()
    temporary = Path(tempfile.mkdtemp(prefix=".x4-manager-new-", dir="/opt"))
    temporary_installed = False
    target_installed = False
    unit_installed = False
    try:
        copy_source(temporary)
        install_python(temporary)
        sys.path.insert(0, str(ROOT))
        from modules import manager_installer as installer_support
        installer_support.install_uninstall_support((ROOT / "scripts/uninstall_manager_root.py").read_bytes())
        os.chown(temporary / "config", user.pw_uid, user.pw_gid)
        os.chmod(temporary / "config", 0o700)
        os.replace(temporary, TARGET)
        temporary_installed = True
        target_installed = True
        write_unit(service_text())
        unit_installed = True
        run(["systemctl", "daemon-reload"], timeout=60)
        run(["systemctl", "enable", "--now", SERVICE], timeout=120)
        require(healthy(version), "Manager did not answer on localhost port 8081")
        print("Installed X4 Manager {}".format(version))
        print("Open http://<printer-IP>:8081 on a device on the same trusted LAN.")
        print("Do not expose port 8081 to the public internet.")
    except BaseException:
        remove_installation(target_installed, unit_installed)
        raise
    finally:
        if not temporary_installed and temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Install X4 Manager on a clean Debian 12+ X4 printer")
    parser.add_argument("--commit", required=True, help="Pinned source commit provided by X4 Admin")
    parser.add_argument("--confirm", action="store_true", required=True,
                        help="Confirm clean installation into /opt/x4-manager")
    args = parser.parse_args()
    try:
        install(args.commit)
    except (InstallError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print("X4 Manager installation failed: {}".format(exc), file=sys.stderr)
        print("No existing Manager directory or service was overwritten.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
