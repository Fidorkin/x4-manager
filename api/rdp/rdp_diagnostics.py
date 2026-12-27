"""Read-only local XRDP inspection. No privilege, network or service changes."""
from pathlib import Path
import stat
import os
import shutil
import subprocess
import pwd
import grp
from emmc.cleanup.emmc_cleanup import debian_version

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
                (args[:2] == ('systemctl','show') and any(line in result.stdout.splitlines() for line in ('LoadState=not-found','LoadState=masked')))) else None
    except (OSError, subprocess.SubprocessError):
        return None


def log_state(path=LOG):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            return 'invalid'
        uid = pwd.getpwnam('xrdp').pw_uid
        # Debian 10's package postinst creates xrdp:adm 0640.
        # Our older zram log repair creates xrdp:xrdp 0640. Both are valid.
        groups = set()
        for name in ('adm', 'xrdp'):
            try:
                groups.add(grp.getgrnam(name).gr_gid)
            except KeyError:
                continue
        if info.st_uid != uid or info.st_gid not in groups or stat.S_IMODE(info.st_mode) != 0o640:
            return 'unexpected_permissions'
        return 'present'
    except FileNotFoundError:
        return 'missing'
    except (OSError, KeyError):
        return None


def package_abbrev():
    try:
        result = subprocess.run(['/usr/bin/dpkg-query','-W','-f=${db:Status-Abbrev}','xrdp'],
                                cwd='/',env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},
                                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                timeout=3,encoding='utf-8',errors='replace')
        if result.returncode == 1 and 'no packages found matching xrdp' in result.stderr:
            return 'un'
        if result.returncode != 0:
            return None
        return result.stdout.strip()
    except (OSError,subprocess.SubprocessError):
        return None


def classify_package(status):
    if status is None:
        return 'unknown'
    if status=='ii':
        return 'installed'
    if status in ('rc','un','pn'):
        return 'absent'
    return 'partial'


def package_state():
    return classify_package(package_abbrev())


def debian_removal_mask(unit, package_status, root=Path('/'), owner=0):
    # deb-systemd-helper records masks it introduces on package removal.
    # Do not manually unmask; the package's own maintainer script handles it.
    if (package_status!='rc' or unit.get('LoadState')!='masked'
            or unit.get('ActiveState')!='inactive' or unit.get('FragmentPath')!='/dev/null'
            or unit.get('DropInPaths')!=''):
        return False
    link = root/'etc/systemd/system/xrdp.service'
    marker = root/'var/lib/systemd/deb-systemd-helper-masked/xrdp.service'
    runtime = root/'run/systemd/system/xrdp.service'
    try:
        # Only trust regular protected ancestry (no redirect through symlinks).
        for path in (link.parent,marker.parent):
            while True:
                info=path.lstat()
                if not stat.S_ISDIR(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022:
                    return False
                if path==root: break
                path=path.parent
        info=link.lstat()
        if (not stat.S_ISLNK(info.st_mode) or info.st_uid!=owner
                or info.st_nlink!=1 or os.readlink(str(link))!='/dev/null'):
            return False
        info=marker.lstat()
        return (stat.S_ISREG(info.st_mode) and info.st_uid==owner
                and info.st_nlink==1 and not info.st_mode&0o022 and info.st_size==0
                and not os.path.lexists(str(runtime)))
    except OSError:
        return False


def inspect():
    version = debian_version()
    mount_info = output('findmnt', '-n', '-o', 'SOURCE,TARGET', '-T', '/var/log')
    parts = (mount_info or '').split()
    mount, target = parts if len(parts) == 2 else (None, None)
    # Exact mount only: a root-filesystem fallback is not the known zram issue.
    properties = output('systemctl', 'show', 'xrdp.service', '--no-pager',
                        '-p', 'LoadState', '-p', 'User', '-p', 'Group', '-p', 'ActiveState',
                        '-p', 'FragmentPath', '-p', 'DropInPaths')
    unit = dict(line.split('=', 1) for line in (properties or '').splitlines() if '=' in line)
    loaded = unit.get('LoadState') == 'loaded'
    user = unit.get('User') if loaded else None
    group = unit.get('Group') if loaded else None
    active = unit.get('ActiveState') if loaded else None
    log = log_state()
    listeners = output('ss', '-H', '-ltn', 'sport = :3389')
    listening = None if listeners is None else bool(listeners)
    status=package_abbrev()
    data = dict(package=classify_package(status), unit=unit.get('LoadState'), debian_removal_mask=debian_removal_mask(unit,status),
                debian=version, log_mount=mount or None, user=user or None,
                group=group or None, log=log, service=active, port_listening=listening)
    # This is a match to the historical fault pattern, NOT authorization to repair.
    data['known_pattern'] = (version == '10' and mount == '/dev/zram1'
                             and target == '/var/log' and user == group == 'xrdp' and log == 'missing'
                             and active == 'failed' and listening is False)
    data['persistent_candidate'] = (version == '10' and mount == '/dev/zram1'
                                    and target == '/var/log' and user == group == 'xrdp'
                                    and log == 'present' and active == 'active' and listening is True)
    data['can_repair'] = False
    return data
