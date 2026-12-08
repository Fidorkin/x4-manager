"""Request a narrowly scoped, root-owned X4 Manager uninstall."""
import json
import os
import pwd
import tempfile
from pathlib import Path

TARGET = Path("/opt/x4-manager")
REQUEST = TARGET / "config/uninstall.request"
TOKEN_RU = "УДАЛИТЬ X4 MANAGER"
TOKEN_EN = "REMOVE X4 MANAGER"
MAX_AGE = 120


def request_uninstall(value):
    if os.geteuid() == 0:
        return False, "web_service_must_not_run_as_root"
    if value not in (TOKEN_RU, TOKEN_EN):
        return False, "confirmation_mismatch"
    try:
        user = pwd.getpwnam("mks")
        if os.geteuid() != user.pw_uid:
            return False, "unexpected_service_user"
        config = TARGET / "config"
        if config.is_symlink() or not config.is_dir() or config.stat().st_uid != user.pw_uid:
            return False, "unsafe_installation"
        if REQUEST.exists() or REQUEST.is_symlink():
            return False, "uninstall_already_requested"
        fd = os.open(REQUEST, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump({"confirm": "REMOVE X4 MANAGER"}, stream)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            REQUEST.unlink(missing_ok=True)
            raise
        return True, "accepted"
    except OSError:
        return False, "request_failed"
