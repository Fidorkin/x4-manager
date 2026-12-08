#!/usr/bin/python3
"""Root-owned systemd helper: remove only the X4 Manager installation."""
import fcntl
import json
import os
import pwd
import shutil
import stat
import subprocess
import time
from pathlib import Path

TARGET = Path("/opt/x4-manager")
REQUEST = TARGET / "config/uninstall.request"
LOCK = Path("/opt/.x4-manager-installer.lock")
TRANSACTION = Path("/opt/.x4-manager-update")
UNITS = Path("/etc/systemd/system")
HELPER = Path("/usr/local/libexec/x4-manager/uninstall.py")
HELPER_SERVICE = UNITS / "x4-manager-uninstall.service"
HELPER_PATH = UNITS / "x4-manager-uninstall.path"
MANAGER_SERVICE = UNITS / "x4-manager.service"
PRESENCE_SERVICE = UNITS / "x4-presence.service"
PRESENCE_TIMER = UNITS / "x4-presence.timer"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def regular(path, owner):
    try:
        st = path.lstat()
        return stat.S_ISREG(st.st_mode) and st.st_uid == owner
    except FileNotFoundError:
        return False


def main():
    time.sleep(2)  # Let the browser receive the accepted response before stopping the app.
    require(os.geteuid() == 0, "root required")
    require(TARGET.is_dir() and not TARGET.is_symlink()
            and TARGET.resolve() == TARGET and TARGET.stat().st_uid == 0,
            "unexpected install directory")
    mks = pwd.getpwnam("mks")
    config = TARGET / "config"
    require(config.is_dir() and not config.is_symlink()
            and config.stat().st_uid == mks.pw_uid, "unexpected Manager config")
    require(regular(REQUEST, mks.pw_uid), "missing or unsafe request")
    request_fd = os.open(REQUEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(request_fd, "rb") as request_file:
        request_stat = os.fstat(request_file.fileno())
        require(stat.S_ISREG(request_stat.st_mode) and request_stat.st_uid == mks.pw_uid
                and request_stat.st_size <= 1024, "unsafe request")
        request_data = request_file.read(1025)
    require(len(request_data) <= 1024, "request too large")
    request = json.loads(request_data.decode("utf-8"))
    require(request == {"confirm": "REMOVE X4 MANAGER"}, "confirmation missing")

    expected_service = b"[Unit]\nDescription=Remove X4 Manager\nAfter=local-fs.target\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/python3 /usr/local/libexec/x4-manager/uninstall.py\nTimeoutStartSec=90\n"
    expected_path = b"[Unit]\nDescription=Watch for an X4 Manager removal request\n\n[Path]\nPathExists=/opt/x4-manager/config/uninstall.request\nUnit=x4-manager-uninstall.service\n\n[Install]\nWantedBy=multi-user.target\n"
    for path, expected in ((HELPER_SERVICE, expected_service), (HELPER_PATH, expected_path)):
        if path.exists() or path.is_symlink():
            require(regular(path, 0) and path.read_bytes() == expected,
                    "unexpected Manager uninstall unit: " + path.name)

    require(regular(MANAGER_SERVICE, 0), "Manager service file missing or unsafe")
    require(regular(HELPER, 0), "uninstall helper missing or unsafe")
    manager_unit = MANAGER_SERVICE.read_text(encoding="utf-8")
    require("User=mks" in manager_unit and "WorkingDirectory=/opt/x4-manager" in manager_unit
            and "ExecStart=/opt/x4-manager/venv/bin/gunicorn" in manager_unit,
            "Manager service does not match the supported installation")

    presence_service = b"[Unit]\nDescription=X4 Manager opt-in statistics synchronization\nAfter=network-online.target\n\n[Service]\nType=oneshot\nUser=mks\nWorkingDirectory=/opt/x4-manager\nExecStart=/opt/x4-manager/venv/bin/python /opt/x4-manager/scripts/send_presence.py\nNoNewPrivileges=true\nTimeoutStartSec=30\n"
    presence_timer = b"[Unit]\nDescription=X4 Manager statistics synchronization every five minutes\n\n[Timer]\nOnBootSec=2min\nOnUnitActiveSec=5min\nAccuracySec=15s\n\n[Install]\nWantedBy=timers.target\n"
    for path, expected in ((PRESENCE_SERVICE, presence_service), (PRESENCE_TIMER, presence_timer)):
        if path.exists() or path.is_symlink():
            require(regular(path, 0) and path.read_bytes() == expected,
                    "unexpected optional X4 Manager unit: " + path.name)

    LOCK.parent.mkdir(mode=0o755, exist_ok=True)
    fd = os.open(LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    lock = os.fdopen(fd, "r")
    st = os.fstat(lock.fileno())
    require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not (st.st_mode & 0o077),
            "unsafe Manager installer lock")
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    require(not TRANSACTION.exists() and not TRANSACTION.is_symlink(),
            "Manager update transaction is active")

    for unit in ("x4-presence.timer", "x4-presence.service", "x4-manager.service",
                 "x4-manager-uninstall.path"):
        subprocess.run(["systemctl", "disable", "--now", unit], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    shutil.rmtree(TARGET)
    for path in (MANAGER_SERVICE, PRESENCE_SERVICE, PRESENCE_TIMER, HELPER_PATH, HELPER_SERVICE):
        path.unlink(missing_ok=True)
    shutil.rmtree(HELPER.parent, ignore_errors=True)
    subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=30)
    lock.close()


if __name__ == "__main__":
    main()
