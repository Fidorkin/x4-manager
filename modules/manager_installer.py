"""Explicit CLI-only source upgrade of an existing trusted Manager install.

No HTTP endpoint, privilege delegation, Klipper or OS changes.
"""
import ast
import fcntl
import hashlib
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request

from modules import manager_bundle as bundle, package_store as store

TARGET = Path("/opt/x4-manager")
SERVICE = "x4-manager.service"
UNINSTALL_HELPER = Path("/usr/local/libexec/x4-manager/uninstall.py")
UNINSTALL_PATH_UNIT = Path("/etc/systemd/system/x4-manager-uninstall.path")
UNINSTALL_SERVICE_UNIT = Path("/etc/systemd/system/x4-manager-uninstall.service")
PARTS = ("app.py", "modules", "templates", "static", "scripts")
MIN_FREE = 512 * 1024**2
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}


class InstallError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise InstallError(message)


def version_at(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    values = [n.value.value for n in tree.body
              if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
              and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets)]
    require(len(values) == 1, "Cannot identify installed version")
    bundle.version_tuple(values[0])
    return values[0]


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, data):
    fd, temp = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def run(args, timeout=30, cwd=None, env=None):
    return subprocess.run(args, timeout=timeout, check=True, cwd=cwd,
                          env=env or ENV, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT).stdout


def service_user():
    data = run(["systemctl", "show", SERVICE, "-p", "User", "-p", "WorkingDirectory"])
    props = dict(line.split("=", 1) for line in data.splitlines() if "=" in line)
    require(props.get("WorkingDirectory") == str(TARGET), "Unexpected service working directory")
    name = props.get("User", "")
    require(bool(re.fullmatch(r"[a-z_][a-z0-9_-]*", name)), "Service must have a non-root user")
    user = pwd.getpwnam(name)
    require(user.pw_uid != 0, "Refusing root service user")
    return user


def healthy(version, attempts=8):
    # Existing LAN installations expose /api/system without authentication.
    opener = build_opener(ProxyHandler({}), store.NoRedirect())
    for attempt in range(attempts):
        try:
            run(["systemctl", "is-active", "--quiet", SERVICE], timeout=3)
            with opener.open(Request("http://127.0.0.1:8081/api/system"), timeout=4) as response:
                raw = response.read(1024 * 1024 + 1)
            if len(raw) <= 1024 * 1024 and json.loads(raw).get("version") == version:
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        if attempt + 1 < attempts:
            time.sleep(1)
    return False


def safe_parts(target):
    require(target.is_dir() and not target.is_symlink() and target.resolve() == target,
            "Unexpected installation directory")
    for name in PARTS:
        p = target / name
        require(not p.is_symlink() and (p.is_file() if name == "app.py" else p.is_dir()),
                "Unexpected source component: " + name)


def materialize(files, destination):
    destination.mkdir(mode=0o755)
    for name, data in files.items():
        require(bundle.allowed(name), "Unexpected bundle path")
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        path.chmod(0o644)
    for directory, _, _ in os.walk(destination, topdown=False):
        sync_dir(Path(directory))


def test_source(files, user):
    # Separate test tree; do not promote files that tests could have modified.
    with tempfile.TemporaryDirectory(prefix="x4-manager-check-") as temp:
        path = Path(temp)
        path.chmod(0o755)
        source = path / "source"
        materialize(files, source)
        # Allow isolated runtime state only inside this separate test copy.
        os.chown(source, user.pw_uid, user.pw_gid)
        python = TARGET / "venv/bin/python"
        output = run(["runuser", "-u", user.pw_name, "--", "env", "-i",
                      "PATH=/usr/bin:/bin", "LC_ALL=C", "HOME=" + str(source),
                      "X4_AUTH_ENABLED=0", "PYTHONDONTWRITEBYTECODE=1",
                      str(python), "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                     timeout=120, cwd=source)
        print(output)


@contextmanager
def install_lock(target):
    # Root-owned sibling of the installation, never a web-writable lock.
    lock = target.parent / ".x4-manager-installer.lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid()
                and not (st.st_mode & 0o077), "Unsafe installer lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def transaction_path(target):
    return target.parent / ".x4-manager-update"


def remove_component(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def move(source, destination):
    os.rename(source, destination)
    sync_dir(source.parent)
    if source.parent != destination.parent:
        sync_dir(destination.parent)


def rollback(target, transaction, start, stop, check):
    state = json.loads((transaction / "state.json").read_text())
    require(state.get("schema") == 1 and state.get("phase") == "switching",
            "Invalid recovery state")
    old = transaction / "old"
    require(old.is_dir() and not old.is_symlink(), "Recovery directory missing")
    # Keep the transaction until a restored version is confirmed.
    stop()
    for name in reversed(PARTS):
        saved, live = old / name, target / name
        if saved.exists():
            remove_component(live)
            move(saved, live)
        else:
            require(live.exists(), "Missing recovery component: " + name)
    safe_parts(target)
    require(version_at(target / "app.py") == state["old_version"], "Restored version mismatch")
    start()
    require(check(state["old_version"]), "Restored service not healthy; recovery retained")
    shutil.rmtree(transaction)
    sync_dir(target.parent)


def switch(target, files, old_version, new_version, start, stop, check):
    safe_parts(target)
    transaction = transaction_path(target)
    require(not transaction.exists() and not transaction.is_symlink(),
            "Interrupted update; run recover first")
    require(version_at(target / "app.py") == old_version, "Installed version changed")
    transaction.mkdir(mode=0o700)
    try:
        materialize({p: d for p, d in files.items() if not p.startswith("tests/")},
                    transaction / "new")
        safe_parts(transaction / "new")
        (transaction / "old").mkdir(mode=0o700)
        write_json(transaction / "state.json", {"schema": 1, "phase": "switching",
                   "old_version": old_version, "new_version": new_version})
        sync_dir(target.parent)
    except BaseException:
        shutil.rmtree(transaction)
        raise
    try:
        stop()
        for name in PARTS:
            move(target / name, transaction / "old" / name)
            move(transaction / "new" / name, target / name)
        start()
        require(check(new_version), "New Manager did not become healthy")
        write_json(transaction / "state.json", {"schema": 1, "phase": "committed",
                   "old_version": old_version, "new_version": new_version})
    except BaseException:
        rollback(target, transaction, start, stop, check)
        raise
    shutil.rmtree(transaction)
    sync_dir(target.parent)


def system_start():
    run(["systemctl", "start", SERVICE])


def system_stop():
    run(["systemctl", "stop", SERVICE])


def read_bundle(path, expected_sha, expected_version, expected_commit):
    require(bundle.SHA.fullmatch(expected_sha) is not None, "Invalid expected SHA-256")
    require(bundle.COMMIT.fullmatch(expected_commit) is not None, "Invalid expected commit")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        st = os.fstat(file.fileno())
        require(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= store.MAX_FILE, "Invalid package size")
        raw = file.read(store.MAX_FILE + 1)
    require(len(raw) <= store.MAX_FILE and hashlib.sha256(raw).hexdigest() == expected_sha,
            "Trusted SHA-256 mismatch")
    old_version = version_at(TARGET / "app.py")
    report, files = bundle.parse(raw, old_version, expected_version, return_files=True)
    require(report["commit"] == expected_commit, "Commit metadata mismatch")
    return report, files


def install_uninstall_support(script_source):
    require(os.geteuid() == 0, "Run this trusted CLI using sudo")
    require(script_source.startswith(b"#!/usr/bin/python3\n"),
            "Invalid Manager uninstall helper")
    directory = UNINSTALL_HELPER.parent
    directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    require(not directory.is_symlink() and directory.resolve() == directory
            and directory.stat().st_uid == 0 and not (directory.stat().st_mode & 0o022),
            "Unsafe uninstall helper directory")
    for path, content, mode in (
        (UNINSTALL_HELPER, script_source, 0o755),
        (UNINSTALL_SERVICE_UNIT, b"[Unit]\nDescription=Remove X4 Manager\nAfter=local-fs.target\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/python3 /usr/local/libexec/x4-manager/uninstall.py\nTimeoutStartSec=90\n", 0o644),
        (UNINSTALL_PATH_UNIT, b"[Unit]\nDescription=Watch for an X4 Manager removal request\n\n[Path]\nPathExists=/opt/x4-manager/config/uninstall.request\nUnit=x4-manager-uninstall.service\n\n[Install]\nWantedBy=multi-user.target\n", 0o644),
    ):
        temporary = path.with_name("." + path.name + ".new")
        temporary.unlink(missing_ok=True)
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chown(temporary, 0, 0)
        os.replace(temporary, path)
        path.chmod(mode)
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", "--now", "x4-manager-uninstall.path"])


def prepare(path, sha, version, commit, apply=False):
    require(os.geteuid() == 0, "Run this trusted CLI using sudo")
    require(shutil.disk_usage(TARGET.parent).free >= MIN_FREE, "Insufficient free space")
    with install_lock(TARGET):
        safe_parts(TARGET)
        require(not transaction_path(TARGET).exists(), "Interrupted update; run recover first")
        user = service_user()
        report, files = read_bundle(path, sha, version, commit)
        require(healthy(report["current_version"], attempts=1),
                "Existing service not healthy or authentication enabled")
        test_source(files, user)
        print("Verified package and passed tests:", version)
        if apply:
            install_uninstall_support(files["scripts/uninstall_manager_root.py"])
            switch(TARGET, files, report["current_version"], version,
                   system_start, system_stop, healthy)
            print("Manager updated:", version)
        else:
            print("Check only: installed Manager unchanged")


def recover():
    require(os.geteuid() == 0, "Run this trusted CLI using sudo")
    with install_lock(TARGET):
        transaction = transaction_path(TARGET)
        require(transaction.is_dir() and not transaction.is_symlink(), "No interrupted update")
        st = transaction.stat()
        require(st.st_uid == 0 and not (st.st_mode & 0o077), "Unsafe recovery directory")
        # No service/source switch can happen before state.json is persisted.
        state_path = transaction / "state.json"
        if not state_path.exists():
            safe_parts(TARGET)
            shutil.rmtree(transaction)
            sync_dir(TARGET.parent)
            return
        state = json.loads(state_path.read_text())
        if state.get("phase") == "committed":
            require(healthy(state["new_version"]), "Committed version not healthy; inspect manually")
            shutil.rmtree(transaction)
            sync_dir(TARGET.parent)
            return
        rollback(TARGET, transaction, system_start, system_stop, healthy)
