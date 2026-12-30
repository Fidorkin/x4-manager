"""Embedded in the root-owned maintenance helper, never imported from writable app by root.

Root only authenticates the existing Manager integration and controls two fixed unit names.
All network access, package handling and file replacement run as mks.
"""
import os
from pathlib import Path
import pwd
import stat
import subprocess
import sys
import tempfile

WORKER='x4-manager-online-update.service'
COMMANDS=('check','verify','update','repair','recover')
CONTROL={'online-service-stop':('stop',False),'online-service-start':('start',False),
         'online-rollback-stop':('stop',True),'online-rollback-start':('start',True)}
RUN={'online-run-'+name:name for name in COMMANDS}
PERMISSIONS=tuple(RUN)+tuple(CONTROL)
PROTOCOL=2


def trusted(path,directory=False):
    mode=path.lstat()
    correct=stat.S_ISDIR(mode.st_mode) if directory else stat.S_ISREG(mode.st_mode)
    if path.resolve()!=path or not correct or mode.st_uid!=0 or mode.st_mode&0o022:
        raise PermissionError('untrusted_manager_system_file')


def verify_unit(u,run):
    # No user-writable scripts are executed by root. The owned unit must still
    # run as mks, with no administrator-supplied overrides or stale unit reload.
    for path in (u.SERVICE,u.SUDOERS,Path(u.HELPER),u.LEDGER):trusted(path)
    trusted(u.LEDGER.parent,True);u.verify()
    migration=u.LEDGER.parent/'port_migration.json'
    if migration.exists() or migration.is_symlink():
        raise RuntimeError('port_migration_requires_putty')
    body=run(['/bin/systemctl','show',u.UNIT,'--all','-p','FragmentPath','-p','DropInPaths',
              '-p','User','-p','NeedDaemonReload','-p','LoadState'],check=True,text=True,
             stdout=subprocess.PIPE,timeout=8).stdout
    value=dict(line.split('=',1) for line in body.splitlines() if '=' in line)
    if (value.get('FragmentPath')!=str(u.SERVICE) or value.get('User')!='mks'
            or value.get('DropInPaths')!='' or value.get('NeedDaemonReload')!='no'
            or value.get('LoadState')!='loaded'):
        raise PermissionError('manager_service_changed')


def pending(u):
    # Only existence/type is examined; never follow user-written links as root.
    if u.ROOT.resolve()!=u.ROOT:raise PermissionError('unsafe_installation_root')
    journal=u.ROOT/'.x4-switch.json'
    try:info=journal.lstat()
    except FileNotFoundError:return False
    if not stat.S_ISREG(info.st_mode) or info.st_size>1048576:raise PermissionError('invalid_switch_journal')
    return True


def launch_command(u,action):
    return ['/bin/systemd-run','--unit='+WORKER,'--collect','--uid=mks',
            '--property=WorkingDirectory='+str(u.ROOT),'--property=Type=exec',
            '--setenv=HOME=/home/mks','/usr/bin/python3','-I','-B',u.HELPER,'online-worker-'+action]


def root_action(u,action,require_idle,run=subprocess.run,verify=verify_unit):
    if action not in PERMISSIONS:raise ValueError('unknown_online_action')
    verify(u,run)
    if action in RUN:
        operation=RUN[action]
        if operation in ('update','repair','recover'):require_idle()
        journal=pending(u)
        if journal!=(operation=='recover'):
            raise RuntimeError('pending_switch_recovery_required' if journal else 'no_pending_switch')
        # A fixed transient unit serializes requests even before the worker gets the file lock.
        run(launch_command(u,operation),check=True,timeout=20,cwd='/',stdin=subprocess.DEVNULL)
        return
    command,rollback=CONTROL[action]
    if not pending(u):raise PermissionError('switch_journal_required')
    if not rollback:require_idle()
    # The caller is already blocked on the shared installer lock. Acquiring
    # that lock here would deadlock. Only the single owned Manager unit is touched.
    run(['/bin/systemctl',command,u.UNIT],check=True,timeout=30,cwd='/',stdin=subprocess.DEVNULL)


def run_worker(u,action,archive):
    if action not in COMMANDS+('prestart',) or pwd.getpwuid(os.geteuid()).pw_name!='mks':
        raise PermissionError('worker_must_run_unprivileged')
    base=u.ROOT/'download'
    if base.resolve()!=base or not base.is_dir():raise ValueError('unsafe_staging_area')
    with tempfile.TemporaryDirectory(dir=str(base),prefix='.online-run-') as name:
        script=Path(name)/'worker.pyz'
        script.write_bytes(archive)
        subprocess.run(['/usr/bin/python3','-I','-B',str(script),action],check=True,cwd=name)


def dispatch(u,action,archive,print_source):
    if len(sys.argv)!=2:raise SystemExit(2)
    if action=='online-protocol':
        print(PROTOCOL);return
    if action.startswith('online-worker-'):
        return run_worker(u,action[len('online-worker-'):],archive)
    if os.geteuid()!=0 or os.environ.get('SUDO_USER')!='mks':raise PermissionError('mks_sudo_required')
    # This source is embedded at build time into the trusted root-owned helper.
    namespace={'__name__':'x4_online_print_guard'}
    exec(compile(print_source,'check_print_state.py','exec'),namespace)
    root_action(u,action,namespace['require_idle'])
