"""PuTTY-only entry to the verified candidate's existing privileged provisioner.

Never invoked by the HTTP service or the background online worker.
"""
from pathlib import Path
from contextlib import nullcontext
import os
import pwd
import subprocess
import sys

from installer.recovery.activation import verify_factory, MARKER
from installer.verification.local_inventory import safe_path
from installer.downloader.transport import check_now


def factory_account():
    """Only the fixed factory mks login may use the known factory default."""
    try:
        account=pwd.getpwuid(os.geteuid())
        return (os.geteuid()!=0 and account.pw_name=='mks'
                and Path(account.pw_dir)==Path('/home/mks'))
    except (KeyError,OSError):
        return False


def factory_profile(candidate,run=subprocess.run):
    """Use the already verified candidate's read-only profile probe; unknown means native sudo."""
    code=("import sys; sys.path.insert(0,sys.argv[1]); "
          "from printer_profiles.detection import observation,x4_model; "
          "print('artillery-x4' if x4_model(observation()) else '')")
    try:
        result=run([sys.executable,'-I','-B','-c',code,str(candidate/'api')],cwd='/',
                   stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                   timeout=6,check=False)
        return 'artillery-x4' if result.returncode==0 and result.stdout.strip()==b'artillery-x4' else None
    except (OSError,subprocess.SubprocessError,AttributeError):
        return None


def interactive_terminal():
    """Only ask for private credentials in the caller's own PuTTY terminal."""
    try:
        fd=os.open('/dev/tty',os.O_RDWR|os.O_NOCTTY)
        try:
            return os.isatty(fd)
        finally:
            os.close(fd)
    except OSError:
        return False


def authorize(run=subprocess.run, is_factory_account=factory_account,
              has_terminal=interactive_terminal, *, factory_profile=None):
    """Existing sudo, optional known factory default, then native sudo prompt.

    Other printer profiles must explicitly opt in to their own known factory
    authorization. No personal password is received by Python or stored.
    """
    options=dict(cwd='/',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
    try:
        result=run(['/usr/bin/sudo','-n','-v'],stdin=subprocess.DEVNULL,**options)
        if not result.returncode:
            return
        if factory_profile=='artillery-x4' and is_factory_account():
            result=run(['/usr/bin/sudo','-S','-p','','-v'],input=b'makerbase\n',**options)
            if not result.returncode:
                return
        if has_terminal():
            # Inherit the actual terminal. sudo handles input without echo;
            # never read, log or pipe a personal password through Manager.
            result=run(['/usr/bin/sudo','-v'],cwd='/',timeout=180)
            if not result.returncode:
                return
    except (OSError,subprocess.TimeoutExpired):
        pass
    raise PermissionError('sudo_authorization_unavailable: authorization failed; installation stopped')


def run_candidate(candidate,root,mode,run=subprocess.run):
    if mode not in ('check','install','upgrade-helper'):raise ValueError('invalid_initial_mode')
    # Import the verified complete candidate, not files from the live installation.
    code="""import sys, os, ipaddress
from pathlib import Path
from contextlib import nullcontext
candidate=Path(sys.argv[1]);root=Path(sys.argv[2]);mode=sys.argv[3]
sys.path[:0]=[str(candidate),str(candidate/'installer'),str(candidate/'core'),str(candidate/'installer/update')]
import clean
from installer.printer_safety.check_print_state import require_idle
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


def provision(candidate,root,catalog,inventory,guard,run=run_candidate,auth=None):
    """Do not grant privileges before verifying the complete candidate and printer."""
    check_now(guard);verify_factory(candidate,catalog,guard)
    if auth is None:
        # The kit name is not evidence that the actual printer is an X4.
        auth=lambda:authorize(factory_profile=factory_profile(candidate))
    pulse=getattr(guard,'pulse',nullcontext)
    if inventory.exists:
        if safe_path(root,'app/.split_runtime').read_text()!=MARKER:
            raise ValueError('unsupported_activation_layout')
        if (root/'.x4-switch.json').exists() or (root/'.x4-switch.json').is_symlink():
            raise ValueError('pending_switch_recovery_required')
        check_now(guard);auth();check_now(guard)
        # The existing provisioner recognizes only the exact old owned unit,
        # helper, ledger and sudo policy. It rolls back its own failed upgrade.
        with pulse():run(candidate,root,'upgrade-helper')
    else:
        with pulse():run(candidate,root,'check')
        check_now(guard);auth();check_now(guard)
        with pulse():run(candidate,root,'install')
