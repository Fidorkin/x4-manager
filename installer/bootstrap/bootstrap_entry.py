"""Bootstrap the independent installer without importing the installed Manager.

Supports clean installation, first migration, checks and verified preparation.
If the independent worker is installed, an update is delegated to it.
"""
import argparse
import json
from pathlib import Path
import os
import pwd
import stat
import shutil
import sys
import tempfile
import subprocess

from installer.printer_safety.check_print_state import require_idle, PrintMonitor
from installer.verification import manifest as m
from installer.installation.candidate import extract, reuse
from installer.verification.local_inventory import Inventory, plan, safe_path, staging_only
from installer.downloader.transport import fetch_catalog, fetch_package, require_online, check_now
from installer.state.operation_state import exclusive, State, atomic_json
from installer.progress.events import emit, reporting
from installer.progress.terminal import Terminal, choose_language, save_language
from installer.progress.status import snapshot, follow
from installer.system.service_control import manager_url

WORKSPACE=Path('/home/mks/x4-manager')


def server_online(root):
    """Honor the installed OFFLINE flag without importing Manager code."""
    if not root.exists():return True
    if root.is_symlink() or root.resolve()!=root:return False
    app=root/'app'
    if not app.exists():return staging_only(root)
    try:
        owner='updater' if safe_path(root,'updater').is_dir() else 'installer'
        if not safe_path(root,owner).is_dir():return False
        mode=safe_path(root,owner+'/.server-mode')
        if not mode.exists():return True
        return mode.is_file() and mode.stat().st_size<=64 and mode.read_text().strip()=='online'
    except (OSError,ValueError):return False


def load_installer(catalog, inventory, work, online, guard, download=fetch_package):
    """Fetch only if absent, old, or damaged. Snapshot current files before import."""
    row=m.validate(catalog)['x4.installer']
    local=inventory.versions.get('x4.installer')
    if local is not None and m.version_key(local)>m.version_key(row['version']):
        raise ValueError('newer_installer_present')
    target=work/'verified';target.mkdir()
    seed=None
    emit('installer','x4.installer')
    check_now(guard);require_online(online)
    if inventory.matches(row,guard):
        reuse(row,inventory,target,guard)
    else:
        base=inventory.root/'download'
        if not base.is_dir() or base.resolve()!=base:raise ValueError('unsafe_download_area')
        archives=base/work.name
        archives.mkdir(mode=0o700,exist_ok=False)
        seed=archives/'installer.zip'
        emit('download','x4.installer')
        download(row,seed,online,guard)
        emit('verify','x4.installer')
        extract(row,seed,target,guard)
    check_now(guard)
    return target,seed


HELPER=Path('/usr/local/sbin/x4-manager-maintenance')


def worker_protocol(helper=HELPER,run=subprocess.run):
    """Only execute a root-owned regular file with no writable parent in this path."""
    if not helper.exists() and not helper.is_symlink():return False
    info=helper.lstat()
    if helper.resolve()!=helper or not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
        raise PermissionError('untrusted_manager_helper')
    for folder in helper.parents:
        meta=folder.stat()
        if meta.st_uid!=0 or meta.st_mode&0o022:raise PermissionError('untrusted_manager_helper_parent')
    result=run(['/usr/bin/python3','-I','-B',str(helper),'online-protocol'],cwd='/',
               stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=10)
    if result.returncode:return False
    if result.stdout.strip()=='1':return 'legacy'
    if result.stdout.strip()!='2':raise ValueError('unsupported_worker_protocol')
    return True


def launch_worker(action,run=subprocess.run,helper=HELPER):
    if action not in ('update','recover'):raise ValueError('invalid_worker_action')
    run(['/usr/bin/sudo','-n',str(helper),'online-run-'+action],check=True,cwd='/',
        stdin=subprocess.DEVNULL,timeout=25)



def execute(root,action,destination=None,fetch=fetch_catalog,load=load_installer,
            invoke=subprocess.run,probe=worker_protocol,launch=launch_worker,monitor=PrintMonitor):
    root=Path(root).absolute();online=lambda:server_online(root)
    journal=root/'.x4-switch.json'
    if action=='recover':
        if not probe():raise ValueError('independent_worker_unavailable')
        monitor()(force=True)
        launch('recover');return 0
    if journal.exists() or journal.is_symlink():raise ValueError('pending_switch_recovery_required')
    if action=='install' and root.exists() and (root/'app').is_dir():
        require_online(online)
        # PuTTY explicitly authorizes provisioning. Do not delegate upgrades to
        # the previous helper: it cannot replace its own privileged executable.
        monitor()(force=True)
    with exclusive(root):
        require_online(online)
        guard=monitor()
        def boundary(force=False):
            require_online(online);guard(force=force)
        boundary.fresh=lambda:boundary(True)
        if action!='check':boundary.fresh()
        emit('checking')
        catalog=fetch(online)
        inventory=Inventory(root);report=plan(catalog,inventory)
        if inventory.exists:
            state=State(root);atomic_json(state.folder/'catalog.json',catalog)
            state.checked(report,catalog['release'])
        if action=='check':
            print(json.dumps(dict(release=catalog['release'],components=report),ensure_ascii=False));return 0
        boundary.fresh()
        if not inventory.exists:
            root.mkdir(mode=0o700,exist_ok=True)
            for name in ('download','temp'):
                safe_path(root,name).mkdir(mode=0o700,exist_ok=True)
        base=root/'temp'
        if base.is_symlink() or not base.is_dir() or base.resolve()!=base:
            raise ValueError('unsafe_staging_area')
        if inventory.exists and safe_path(root,'app/.split_runtime').read_text()!='printer_data\nservices\nstate\nstorage\ndownload\n':
            raise ValueError('unsupported_activation_layout')
        with tempfile.TemporaryDirectory(dir=str(base),prefix='.installer-bootstrap-') as name:
            work=Path(name)
            if action=='prepare':
                target=Path(destination).absolute()
            else:
                target=base/('candidate-'+work.name[len('.installer-bootstrap-'):])
            if target.parent!=base or target.exists() or target.is_symlink():
                raise ValueError('destination_outside_staging_area')
            try:
                verified,seed=load(catalog,inventory,work,online,boundary)
                metadata=work/'catalog.json';atomic_json(metadata,catalog)
                invoke([sys.executable,'-I','-B','-c',
                    'import sys; sys.path.insert(0,sys.argv.pop(1)); from installer.installation.prepare_entry import main; main()',
                    str(verified),str(root),str(metadata),str(target),str(seed or ''),action],check=True,cwd=str(work))
            finally:
                if action=='install' and target.exists() and not target.is_symlink():shutil.rmtree(target)
                archives=root/'download'/work.name
                if archives.is_dir() and not archives.is_symlink():shutil.rmtree(archives)
        if action=='prepare':print('Verified candidate: '+str(target))

        return 0


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install','check','prepare','recover'],default='install',nargs='?')
    parser.add_argument('--destination',type=Path,help='A new staging directory for prepare')
    args=parser.parse_args(argv)
    if pwd.getpwuid(os.geteuid()).pw_name!='mks' or Path.home()!=WORKSPACE.parent:
        parser.error('Run as mks, not root')
    if (args.action=='prepare')!=(args.destination is not None):parser.error('Only prepare needs --destination')
    # Keep check stdout machine-readable and prepare scriptable.
    if args.action in ('check','prepare'):
        return execute(WORKSPACE,args.action,args.destination)
    language=choose_language(WORKSPACE)
    terminal=Terminal(language)
    os.environ['X4_TERMINAL_LANGUAGE']=language
    save_language(WORKSPACE,language)
    result=[]
    def launch(action):
        baseline,_=snapshot(WORKSPACE)
        terminal.report('waiting',action)
        launch_worker(action)
        phase,error=follow(WORKSPACE,action,baseline,terminal)
        result.append((phase,error))
    try:
        terminal.report('starting')
        def invoke(*args,**kwargs):
            terminal.handoff()
            return subprocess.run(*args,**kwargs)
        with terminal.pulse(), reporting(terminal.report):
            execute(WORKSPACE,args.action,args.destination,launch=launch,invoke=invoke)
        phase,error=result[0] if result else ('completed','')
        terminal.finish(phase,error)
        if phase not in ('completed','up_to_date'):
            terminal.say('log','journalctl -u x4-manager-online-update.service')
            return 1
        save_language(WORKSPACE,language)
        url=manager_url(WORKSPACE)
        if url:
            print('X4 Manager '+url,flush=True)
        else:
            terminal.say('no_url')
        return 0
    except KeyboardInterrupt:
        terminal.finish('unknown_status')
        return 130
    except Exception as error:
        # File paths and command output may contain private information.
        code=str(error)
        if len(code)>80 or not code.replace('_','').isalnum():
            code=type(error).__name__
        terminal.finish('failed',code)
        return 1


if __name__=='__main__':raise SystemExit(main())
