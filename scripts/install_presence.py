"""Install the optional timer using the existing Manager service account."""
import os
import pwd
import re
import subprocess
from pathlib import Path

ROOT = Path("/opt/x4-manager")
UNIT_DIR = Path("/etc/systemd/system")

def run(*args):
    return subprocess.check_output(args, text=True, timeout=30).strip()

def main():
    if os.geteuid() != 0:
        raise SystemExit("Run as root")
    user = run("systemctl", "show", "x4-manager.service", "-p", "User", "--value")
    directory = run("systemctl", "show", "x4-manager.service", "-p", "WorkingDirectory", "--value")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user) or pwd.getpwnam(user).pw_uid == 0 or directory != str(ROOT):
        raise SystemExit("Unexpected Manager service configuration")
    if not (ROOT / "venv/bin/python").is_file() or not (ROOT / "scripts/send_presence.py").is_file():
        raise SystemExit("Manager sender not installed")
    service = f"""[Unit]
Description=X4 Manager opt-in statistics synchronization
After=network-online.target

[Service]
Type=oneshot
User={user}
WorkingDirectory={ROOT}
ExecStart={ROOT}/venv/bin/python {ROOT}/scripts/send_presence.py
NoNewPrivileges=true
TimeoutStartSec=30
"""
    timer = """[Unit]
Description=X4 Manager statistics synchronization every five minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=15s

[Install]
WantedBy=timers.target
"""
    for name, content in (("x4-presence.service", service), ("x4-presence.timer", timer)):
        path = UNIT_DIR / name
        if path.is_symlink() or (path.exists() and path.read_text() != content):
            raise SystemExit("Existing unit differs: " + name)
    for name, content in (("x4-presence.service", service), ("x4-presence.timer", timer)):
        path = UNIT_DIR / name
        if not path.exists():
            with path.open("x") as stream:
                stream.write(content)
            path.chmod(0o644)
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", "--now", "x4-presence.timer")
    run("systemctl", "is-active", "x4-presence.timer")

if __name__ == "__main__":
    main()
