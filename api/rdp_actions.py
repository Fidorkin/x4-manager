"""Installation-client-only actions for the RDP card."""
import stat
import subprocess
from pathlib import Path
import components
import printer_selection
import rdp_diagnostics
import rdp_repair
import rdp_packages
import portable
from runtime_paths import UNINSTALLER

HELPER = Path('/usr/local/sbin/x4-manager-maintenance')


def ready(app):
    try:
        info = HELPER.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                or HELPER.read_bytes() != (UNINSTALLER/'cleanup.py').read_bytes()):
            return False
        state = printer_selection.state(app)
        if state['status'] != 'match' or state['selected']['manufacturer'] != 'artillery':
            return False
        components.idle()
        return True
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        return False


def handle(app, action):
    # Boolean compatibility for previous internal callers.
    action = ('rdp-repair' if action else 'rdp-check') if isinstance(action,bool) else action
    report = rdp_diagnostics.inspect()
    authorized = ready(app)
    report['can_repair'] = authorized and bool(report.get('known_pattern')) and rdp_repair.eligible(report)
    report['can_install'] = authorized and portable.server_online(app) and rdp_packages.allowed(report,'install')
    report['can_remove'] = authorized and rdp_packages.allowed(report,'remove')
    if action == 'rdp-check':
        return report
    choices={'rdp-repair':('can_repair','rdp-log-fix',100),
             'rdp-install':('can_install','rdp-install',550),
             'rdp-remove':('can_remove','rdp-remove',550)}
    flag,command,timeout=choices[action]
    if report.get(flag) is not True:
        raise RuntimeError('Action no longer available')
    try:
        result = subprocess.run(['/usr/bin/sudo','-n',str(HELPER),command],
                                cwd='/', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=timeout)
        return {'ok':result.returncode == 0}
    except (OSError,subprocess.SubprocessError):
        return {'ok':False}
