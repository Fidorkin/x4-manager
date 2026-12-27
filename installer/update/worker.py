"""The independent unprivileged operation runner. Holds the workspace lock throughout."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from installer.printer_safety.check_print_state import PrintMonitor,PrintBlocked
from installer.verification import manifest as m
from installer.verification.helper_identity import catalog_matches
from installer.bootstrap.bootstrap_entry import server_online, load_installer, WORKSPACE
from installer.verification.local_inventory import Inventory,plan,safe_path,read_json
from installer.state.operation_state import State,exclusive,atomic_json
from installer.downloader.transport import fetch_catalog,require_online,Offline
from installer.recovery.activation import JOURNAL,recover
from installer.system.service_control import Service
from installer.progress.events import reporting
from installer.verification.maintenance_inventory import report as maintenance_report, installed
from installer.update.selection import select
from installer.update.selected_activation import apply as apply_selected

ACTIONS=('check','verify','update','repair','recover')


def needs_switch(report,inventory):
    if any(row['state']=='newer' for row in report):raise ValueError('newer_component_present')
    if any(row['state'] in ('missing','repair','update') for row in report):return True
    for row in report:
        if row['state']=='withdrawn':
            uid=row['id'];folder=inventory.paths.get(uid)
            if folder is None or uid.split('.')[1] not in ('module','extension'):continue
            kind=uid.split('.')[1]
            if not read_json(safe_path(folder,kind+'.json')).get('disabled',False):return True
    return False


def execute(root,action,fetch=fetch_catalog,monitor=PrintMonitor,service_factory=Service,invoke=subprocess.run,load=load_installer,helper_match=catalog_matches,require_selection=False):
    if action not in ACTIONS:raise ValueError('unknown_operation')
    root=Path(root).absolute()
    with exclusive(root):
        if not (root/'app').is_dir():raise ValueError('existing_installation_required')
        state=State(root);cache=safe_path(state.folder,'catalog.json')
        online=lambda:server_online(root)
        state.update(action,'starting')
        def progress(phase,component=None,done=None,total=None):
            state.update(action,phase,component,done,total)
        # A check may run during printing. All archive and activation work is guarded.
        guard=monitor()
        def boundary(force=False):
            require_online(online);guard(force=force)
        boundary.fresh=lambda:boundary(True)
        try:
            journal=safe_path(root,JOURNAL)
            if journal.exists() and action!='recover':
                raise ValueError('pending_switch_recovery_required')
            if action=='recover':
                if not journal.exists():raise ValueError('no_pending_switch')
                guard(force=True)
                # Only rollback an already interrupted transaction. No forward install or download.
                recover(root,service_factory(),progress)
                progress('completed');return
            request=safe_path(state.folder,'selection.json')
            selected=None
            if action in ('check','verify') and request.exists():
                # Explicit new check invalidates a request left by an interrupted worker.
                request.unlink()
            if action in ('update','repair') and request.exists():
                selected=read_json(request);request.unlink()
                if not isinstance(selected,dict) or set(selected)!={'ids','confirmed','release'}:raise ValueError('invalid_selection')
            elif action in ('update','repair') and require_selection:raise ValueError('selection_required')
            if action=='verify':
                progress('verifying')
                catalog=m.parse(cache.read_bytes()) if cache.is_file() and cache.stat().st_size<=m.MAX_MANIFEST else None
                if catalog is None:raise ValueError('local_catalog_unavailable')
                state.verified(maintenance_report(root,catalog,verify=True,online=False))
                progress('completed');return
            if action in ('update','repair'):boundary.fresh()
            progress('checking')
            require_online(online);catalog=fetch(online)
            inventory=Inventory(root);report=maintenance_report(root,catalog,verify=True,online=True)
            require_online(online);atomic_json(cache,catalog);state.checked(report,catalog['release'])
            if action=='check':
                progress('completed');return
            boundary.fresh()
            if selected is not None:
                order,aliases,previous=select(root,catalog,selected['ids'])
                if catalog['release']!=selected['release'] or set(order)!=set(selected['confirmed']):raise ValueError('selection_changed')
                if 'x4.uninstaller' in order and not helper_match(catalog):raise ValueError('helper_upgrade_requires_putty')
                with reporting(progress):
                    apply_selected(root,catalog,order,aliases,previous,service_factory(guard=boundary),online,boundary,progress)
                state.verified(maintenance_report(root,catalog,verify=True,online=True))
                progress('completed');return
            # Legacy helper path is kept for old tests and compatibility; the new HTTP API
            # never sends an update or repair without explicit selection.
            report=plan(catalog,inventory)
            if not helper_match(catalog):raise ValueError('helper_upgrade_requires_putty')
            if not needs_switch(report,inventory):
                progress('up_to_date');return
            base=safe_path(root,'temp')
            if not base.is_dir():raise ValueError('unsafe_staging_area')
            with tempfile.TemporaryDirectory(dir=str(base),prefix='.online-worker-') as name:
                work=Path(name)
                progress('installer')
                candidate=base/('candidate-'+work.name[len('.online-worker-'):])
                try:
                    with reporting(progress):
                        verified,seed=load(catalog,inventory,work,online,boundary)
                    metadata=work/'catalog.json';atomic_json(metadata,catalog)
                    invoke([sys.executable,'-I','-B','-c',
                        'import sys; sys.path.insert(0,sys.argv.pop(1)); from installer.installation.prepare_entry import main; main()',
                        str(verified),str(root),str(metadata),str(candidate),str(seed or ''),action],
                        check=True,cwd=str(work))
                finally:
                    if candidate.exists() and not candidate.is_symlink():shutil.rmtree(candidate)
                    archives=root/'download'/work.name
                    if archives.is_dir() and not archives.is_symlink():shutil.rmtree(archives)
            state.verified(plan(catalog,Inventory(root)))
            progress('completed')
        except BaseException as error:
            previous=state.read().get('operation') or {}
            if isinstance(error,subprocess.CalledProcessError) and previous.get('phase') in ('blocked','failed'):
                raise
            phase='blocked' if isinstance(error,(PrintBlocked,Offline)) else 'failed'
            # Errors are machine-readable, without leaking file names, commands or secrets.
            code=str(error) if isinstance(error,(PrintBlocked,Offline,ValueError)) and str(error).replace('_','').isalnum() and len(str(error))<=80 else type(error).__name__
            state.update(action,phase,error=code)
            raise


def prestart(root,monitor=PrintMonitor):
    """Run before the Manager imports runtime_paths after a reboot.

    During an active switch the existing lock is held by the worker. In that case
    don't wait/deadlock: the normal startup gate checks that the new tree is coherent.
    """
    root=Path(root).absolute()
    journal=root/JOURNAL
    if not journal.exists() and not journal.is_symlink():return 'none'
    # Only the online journal belongs to this recovery engine.
    try:record=read_json(safe_path(root,JOURNAL))
    except FileNotFoundError:return 'none'
    if not isinstance(record,dict) or record.get('operation')!='online-update-v1':return 'other'
    try:
        with exclusive(root):
            if not journal.exists():return 'none'
            guard=monitor();guard(force=True)
            state=State(root)
            state.update('recover','starting')
            recover(root,None,lambda phase,component:state.update('recover',phase,component),prestart=True)
            state.update('recover','recovered_files')
            return 'recovered'
    except BlockingIOError:return 'deferred'


def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ACTIONS+('prestart',):raise SystemExit(2)
    import os,pwd
    if pwd.getpwuid(os.geteuid()).pw_name!='mks':raise SystemExit('Run installer worker as mks')
    if sys.argv[1]=='prestart':prestart(WORKSPACE)
    else:execute(WORKSPACE,sys.argv[1],require_selection=True)


if __name__=='__main__':main()
