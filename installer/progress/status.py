"""Watch the independent worker without treating launch acceptance as success."""
import time
import subprocess
from pathlib import Path
from installer.verification.local_inventory import safe_path, read_json

UNIT = 'x4-manager-online-update.service'
TERMINAL = {'completed', 'up_to_date', 'blocked', 'failed'}

def snapshot(root):
    try:
        path = safe_path(Path(root), 'data/installer/status.json')
        info = path.stat()
        return (info.st_ino, info.st_mtime_ns), read_json(path).get('operation')
    except (OSError, ValueError, AttributeError):
        return None, None

def unit_active(run=subprocess.run):
    result = run(['/bin/systemctl','show',UNIT,'-p','ActiveState','--value'],
                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=5)
    return result.returncode == 0 and result.stdout.strip() in ('activating','active','deactivating','reloading')

def follow(root, action, baseline, terminal, active=unit_active, sleep=time.sleep, clock=time.monotonic):
    deadline = clock() + 3600
    observed = None
    changed = baseline
    inactive_since = None
    while clock() < deadline:
        stamp, entry = snapshot(root)
        if stamp is not None and stamp != changed and isinstance(entry, dict) and entry.get('operation') == action:
            changed = stamp
            observed = entry
            if entry.get('phase') not in TERMINAL:
                terminal.report(entry.get('phase','waiting'), entry.get('component'),entry.get('done'),entry.get('total'))
        try:running = active()
        except (OSError,subprocess.SubprocessError):return "unknown_status",""
        if running:
            inactive_since = None
        else:
            if inactive_since is None:
                inactive_since = clock()
            if clock() - inactive_since >= 2:
                # A non-terminal last stage may indicate a crash or interruption.
                if observed and observed.get('phase') in TERMINAL:
                    return observed['phase'], observed.get('error') or ''
                return 'unknown_status',''
        terminal.heartbeat()
        sleep(.5)
    return 'unknown_status',''
