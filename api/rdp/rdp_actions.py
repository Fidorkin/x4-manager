"""Installation-client-only actions for the RDP card."""
import stat
import subprocess
from pathlib import Path
import components
from printer_profiles import printer_selection
from rdp import rdp_diagnostics
from rdp import rdp_repair
from rdp.packages import rdp_packages
from rdp.packages import rdp_repositories
from operations import operation_progress
import portable
from runtime_paths import UNINSTALLER

HELPER = Path('/usr/local/sbin/x4-manager-maintenance')


def readiness(app):
    try:
        info = HELPER.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                or HELPER.read_bytes() != (UNINSTALLER/'cleanup.py').read_bytes()):
            return "helper"
    except (OSError,ValueError):
        return "helper"
    try:
        state = printer_selection.state(app)
        if state['status'] != 'match' or state['selected']['manufacturer'] != 'artillery':
            return "model"
        components.idle()
        return None
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        return "busy_or_unavailable"


def handle(app, action, progress=None):
    # Boolean compatibility for previous internal callers.
    action = ('rdp-repair' if action else 'rdp-check') if isinstance(action,bool) else action
    if progress: progress("check")
    report = rdp_diagnostics.inspect()
    reason = readiness(app)
    authorized = reason is None
    online = portable.server_online(app)
    repo = rdp_repositories.status(report.get('debian'))
    report['repositories'] = repo
    report['blocked_reason'] = reason or ('offline' if not online else 'repositories' if repo=='legacy' else 'repository_format' if repo=='unsupported' else None)
    report['can_repositories'] = authorized and online and repo=='legacy'
    report['boot_log_fix'] = rdp_repair.config_state()
    report['can_repair'] = authorized and rdp_repair.eligible(report)
    report['can_install'] = authorized and online and repo not in ('legacy','unsupported') and rdp_packages.allowed(report,'install')
    report['can_remove'] = authorized and rdp_packages.allowed(report,'remove')
    if action == 'rdp-check':
        return report
    choices={'rdp-repair':('can_repair','rdp-log-fix',100),
             'rdp-install':('can_install','rdp-install',550),
             'rdp-remove':('can_remove','rdp-remove',550),
             'rdp-repositories':('can_repositories','rdp-repositories',450)}
    flag,command,timeout=choices[action]
    if report.get(flag) is not True:
        raise RuntimeError('Action no longer available')
    try:
        args = ['/usr/bin/sudo','-n',str(HELPER),command]
        if progress:
            code = operation_progress.consume(args,timeout,lambda line: operation_progress.helper_stage(line,progress),stderr=subprocess.DEVNULL)
        else:
            code = subprocess.run(args,cwd='/',stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout).returncode
        return {'ok':code == 0, 'reason': None if code==0 else ('archive_verification' if action=='rdp-repositories' else 'apt_or_service')}
    except (OSError,subprocess.SubprocessError):
        return {'ok':False}
