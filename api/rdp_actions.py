"""Installation-client-only actions for the RDP card."""
import stat
import subprocess
from pathlib import Path
import components
import printer_selection
import rdp_diagnostics
import rdp_repair
from runtime_paths import UNINSTALLER

HELPER = Path('/usr/local/sbin/x4-manager-maintenance')


def ready(app, report):
    if not rdp_repair.eligible(report):
        return False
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


def handle(app, repair):
    report = rdp_diagnostics.inspect()
    if report.get('known_pattern'):
        report['can_repair'] = ready(app, report)
    if not repair:
        return report
    if report.get('can_repair') is not True:
        raise RuntimeError('Repair no longer available')
    try:
        result = subprocess.run(['/usr/bin/sudo','-n',str(HELPER),'rdp-log-fix'],
                                cwd='/', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=100)
        return {'ok':result.returncode == 0}
    except (OSError,subprocess.SubprocessError):
        return {'ok':False}
