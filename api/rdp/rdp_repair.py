"""Fixed XRDP log repair, also embedded in the installed maintenance helper."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
from rdp import rdp_diagnostics as diag

DIRECTORY = Path('/etc/systemd/system/xrdp.service.d')
NAME = '20-xrdp-log.conf'
CONFIG = b"""[Unit]
After=armbian-zram-config.service armbian-ramlog.service
RequiresMountsFor=/var/log

[Service]
ExecStartPre=+/bin/sh -c 'echo "f /var/log/xrdp.log 0640 xrdp xrdp - -" | /usr/bin/systemd-tmpfiles --create -'
"""


def trusted_dir(path, owner):
    info = path.lstat()
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == owner
            and not info.st_mode & 0o022 and path.resolve() == path)


def config_state(directory=DIRECTORY, owner=0):
    try:
        if not trusted_dir(directory.parent, owner):
            return 'blocked'
        try:
            if not trusted_dir(directory, owner):
                return 'blocked'
            path = directory / NAME
            info = path.lstat()
        except FileNotFoundError:
            return 'absent'
        if (stat.S_ISREG(info.st_mode) and info.st_uid == owner and info.st_nlink == 1
                and not info.st_mode & 0o022 and info.st_size == len(CONFIG)
                and path.read_bytes() == CONFIG):
            return 'installed'
    except OSError:
        pass
    return 'blocked'


def eligible(report, directory=DIRECTORY, owner=0):
    state = config_state(directory, owner)
    if not (report.get('known_pattern') or report.get('persistent_candidate') and state == 'absent'):
        return False
    return (state in ('absent','installed')
            and diag.output('systemctl','is-enabled','xrdp.service') == 'enabled'
            and os.access('/usr/bin/systemd-tmpfiles', os.X_OK))


def systemctl(*args):
    subprocess.run(['/bin/systemctl', *args], check=True, timeout=15, cwd='/',
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'})


def repair(idle, directory=DIRECTORY, owner=0, progress=None):
    if progress: progress("check")
    idle()
    if not eligible(diag.inspect(), directory, owner):
        raise RuntimeError('XRDP conditions changed')
    if progress: progress('repair_config')
    directory.mkdir(mode=0o755, exist_ok=True)
    state = config_state(directory, owner)
    if state == 'blocked':
        raise RuntimeError('Existing XRDP configuration')
    path = directory / NAME
    created = None
    try:
        if state == 'absent':
            with tempfile.NamedTemporaryFile(dir=str(directory)) as tmp:
                tmp.write(CONFIG)
                tmp.flush()
                os.fchmod(tmp.fileno(), 0o644)
                os.fsync(tmp.fileno())
                idle()
                os.link(tmp.name, str(path))  # never replace an existing file
                created = os.fstat(tmp.fileno())
        systemctl('daemon-reload')
        before = diag.inspect()
        if config_state(directory, owner) != 'installed' or not (before.get('known_pattern') or before.get('persistent_candidate')):
            raise RuntimeError('Recheck XRDP')
        idle()
        if before.get('known_pattern'):
            if progress: progress('start_service')
            systemctl('start','xrdp.service')
            time.sleep(3)
        # When the user already restored the log manually, preserve the running session.
        if progress: progress('verify')
        report = diag.inspect()
        if not (report['service']=='active' and report['port_listening'] is True
                and report['log']=='present'):
            raise RuntimeError('XRDP start not verified')
    except Exception:
        # Keep logs and all pre-existing or changed administrator files.
        if (created is not None and config_state(directory, owner)=='installed'
                and os.path.samestat(created, path.lstat())):
            path.unlink()
            systemctl('daemon-reload')
        raise
