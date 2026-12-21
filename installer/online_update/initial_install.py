"""PuTTY-only entry to the verified candidate's existing privileged provisioner.

Never invoked by the HTTP service or the background online worker.
"""
from pathlib import Path
import os
import pwd
import subprocess
import sys

from .activation import verify_factory, MARKER
from .local_inventory import safe_path
from .transport import check_now


def factory_account():
    """Only the fixed factory mks login may use the known factory default."""
    try:
        account=pwd.getpwuid(os.geteuid())
        return (os.geteuid()!=0 and account.pw_name=='mks'
                and Path(account.pw_dir)==Path('/home/mks'))
    except (KeyError,OSError):
        return False


def authorize(run=subprocess.run, is_factory_account=factory_account):
    # No interactive sudo. The public factory default is supplied once,
    # only for the authorized local factory account after verified preflight.
    options=dict(cwd='/',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
    try:
        result=run(['/usr/bin/sudo','-n','-v'],stdin=subprocess.DEVNULL,**options)
        if not result.returncode:
            return
        if is_factory_account():
            result=run(['/usr/bin/sudo','-S','-p','','-v'],input=b'makerbase\n',**options)
            if not result.returncode:
                return
    except (OSError,subprocess.TimeoutExpired):
        pass
    raise PermissionError('sudo_authorization_unavailable: automatic authorization failed; installation stopped')


def run_candidate(candidate,root,mode,run=subprocess.run):
    if mode not in ('check','install','upgrade-helper'):raise ValueError('invalid_initial_mode')
    # Import the verified complete candidate, not files from the live installation.
    code="""import sys, os, ipaddress
from pathlib import Path
candidate=Path(sys.argv[1]);root=Path(sys.argv[2]);mode=sys.argv[3]
sys.path[:0]=[str(candidate/'installer'),str(candidate/'core'),str(candidate/'updater')]
import clean
from check_print_state import require_idle
require_idle()
if mode=='upgrade-helper':
 clean.privileged('check-helper')
 require_idle()
 clean.privileged('upgrade-helper')
else:
 import home_install
 host=home_install._lan_address()
 if host=='127.0.0.1':raise ValueError('local_printer_address_required')
 client=ipaddress.IPv4Address(os.environ.get('SSH_CONNECTION','').split()[0] if os.environ.get('SSH_CONNECTION') else '127.0.0.1')
 if mode=='check':
  clean.check(root,candidate);clean.privileged('check')
 else:
  clean.install(root,candidate,host,client)
"""
    run([sys.executable,'-I','-B','-c',code,str(candidate),str(root),mode],check=True,cwd=str(candidate))


def provision(candidate,root,catalog,inventory,guard,run=run_candidate,auth=authorize):
    """Do not grant privileges before verifying the complete candidate and printer."""
    check_now(guard);verify_factory(candidate,catalog,guard)
    if inventory.exists:
        if safe_path(root,'app/.split_runtime').read_text()!=MARKER:
            raise ValueError('unsupported_activation_layout')
        if (root/'.x4-switch.json').exists() or (root/'.x4-switch.json').is_symlink():
            raise ValueError('pending_switch_recovery_required')
        check_now(guard);auth();check_now(guard)
        # The existing provisioner recognizes only the exact old owned unit,
        # helper, ledger and sudo policy. It rolls back its own failed upgrade.
        run(candidate,root,'upgrade-helper')
    else:
        run(candidate,root,'check')
        check_now(guard);auth();check_now(guard)
        run(candidate,root,'install')
