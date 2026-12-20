"""Read-only local XRDP inspection. No privilege, network or service changes."""
from pathlib import Path
import stat
import shutil
import subprocess
import pwd
import grp
from emmc_cleanup import debian_version

LOG = Path('/var/log/xrdp.log')


def output(*args):
    path = shutil.which(args[0], path='/usr/sbin:/usr/bin:/sbin:/bin')
    if path is None:
        return None
    try:
        result = subprocess.run((path, *args[1:]), cwd='/', stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=3, encoding='utf-8', errors='replace')
        return result.stdout.strip() if (result.returncode == 0 or
                (args[:2] == ('systemctl','show') and 'LoadState=not-found' in result.stdout.splitlines())) else None
    except (OSError, subprocess.SubprocessError):
        return None


def log_state(path=LOG):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            return 'invalid'
        uid = pwd.getpwnam('xrdp').pw_uid
        gid = grp.getgrnam('xrdp').gr_gid
        if info.st_uid != uid or info.st_gid != gid or stat.S_IMODE(info.st_mode) != 0o640:
            return 'unexpected_permissions'
        return 'present'
    except FileNotFoundError:
        return 'missing'
    except (OSError, KeyError):
        return None


def package_state():
    try:
        result = subprocess.run(['/usr/bin/dpkg-query','-W','-f=${db:Status-Abbrev}','xrdp'],
                                cwd='/',env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},
                                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                timeout=3,encoding='utf-8',errors='replace')
        if result.returncode == 1 and 'no packages found matching xrdp' in result.stderr:
            return 'absent'
        if result.returncode != 0:
            return 'unknown'
        status=result.stdout.strip()
        if status=='ii':
            return 'installed'
        if status in ('rc','un','pn'):
            return 'absent'
        return 'partial'
    except (OSError,subprocess.SubprocessError):
        return 'unknown'


def inspect():
    version = debian_version()
    mount_info = output('findmnt', '-n', '-o', 'SOURCE,TARGET', '-T', '/var/log')
    parts = (mount_info or '').split()
    mount, target = parts if len(parts) == 2 else (None, None)
    # Exact mount only: a root-filesystem fallback is not the known zram issue.
    properties = output('systemctl', 'show', 'xrdp.service', '--no-pager',
                        '-p', 'LoadState', '-p', 'User', '-p', 'Group', '-p', 'ActiveState')
    unit = dict(line.split('=', 1) for line in (properties or '').splitlines() if '=' in line)
    loaded = unit.get('LoadState') == 'loaded'
    user = unit.get('User') if loaded else None
    group = unit.get('Group') if loaded else None
    active = unit.get('ActiveState') if loaded else None
    log = log_state()
    listeners = output('ss', '-H', '-ltn', 'sport = :3389')
    listening = None if listeners is None else bool(listeners)
    data = dict(package=package_state(), unit=unit.get('LoadState'), debian=version, log_mount=mount or None, user=user or None,
                group=group or None, log=log, service=active, port_listening=listening)
    # This is a match to the historical fault pattern, NOT authorization to repair.
    data['known_pattern'] = (version == '10' and mount == '/dev/zram1'
                             and target == '/var/log' and user == group == 'xrdp' and log == 'missing'
                             and active == 'failed' and listening is False)
    data['can_repair'] = False
    return data
