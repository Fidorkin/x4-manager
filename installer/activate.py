"""Activate a verified, unpacked kit on an existing X4 systemd installation."""
import argparse
import ctypes
import shutil
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
from http.client import HTTPConnection, HTTPException

HERE = Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent),str(HERE)]
import stage
from installer.installation import switch_runtime
import components as c
import portable as p

WORKSPACE = Path('/home/mks/x4-manager')
UNIT = 'x4-manager-home.service'
PENDING = '.x4-switch.json'


def sync_dir(folder):
    fd=os.open(str(folder),os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def identity(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError('Unsafe application directory')
    st=path.stat()
    return [st.st_dev,st.st_ino]


def health(host,port,expected):
    conn=HTTPConnection(host,port,timeout=3)
    try:
        for route in ('/api/system','/','/app.js','/app.css'):
            conn.request('GET',route)
            response=conn.getresponse()
            body=response.read(2097153)
            if response.status!=200 or not body or len(body)>2097152:
                return False
            if route=='/api/system':
                data=json.loads(body)
                if (not isinstance(data,dict) or data.get('manager_id')!='x4-manager' or data.get('version')!=expected['core_version']
                        or data.get('api_version')!=expected['api_version']
                        or data.get('installer_version')!=expected['installer_version']):
                    return False
            elif route=='/' and b'id="app-shell"' not in body:
                return False
            elif route=='/app.css' and b'.card' not in body:
                return False
            elif route=='/app.js' and b'X4PublishedLayout' not in body:
                return False
        return True
    except (OSError,ValueError,HTTPException):
        return False
    finally:
        conn.close()


class Service:
    def __init__(self):
        sys.path.insert(0,str(stage.CORE))
        import home_install
        if os.geteuid()==0 or home_install._workspace()!=WORKSPACE:
            raise ValueError('Run as mks')
        if home_install.SERVICE_PATH.is_symlink() or home_install.SERVICE_PATH.read_text()!=home_install.SERVICE_UNIT:
            raise ValueError('Unexpected systemd unit')
        self.host=home_install._lan_address()

    def control(self,verb):
        subprocess.run(['sudo','-n','systemctl',verb,UNIT],check=True,timeout=45)

    def verify(self,app):
        info=p.read(p.release_file(app,'build_info.json'))
        for _ in range(12):
            if health(self.host,8088,info):
                return
            time.sleep(1)
        raise RuntimeError('X4 service check failed')


def clear(root):
    (root/PENDING).unlink()
    sync_dir(root)


def backup_version(version):
    if not isinstance(version,str) or not re.fullmatch(r'[0-9]+[.][0-9]+[.][0-9]+(?:-[a-z0-9.-]+)?',version) or len(version)>80:
        raise ValueError('Invalid backup version')
    return version


def backup_parent(root,version=None,create=False):
    base=root
    for name in ('backups',) + (('app',backup_version(version)) if version is not None else ()):
        path=base/name
        if create and not path.exists() and not path.is_symlink():
            path.mkdir(mode=0o700)
            sync_dir(base)
        base=p.child(base,name)
        if base.resolve()!=base or identity(base)[0]!=identity(root)[0]:
            raise ValueError('Unsafe backup container')
    return base


def backup_slot(root,record):
    name=record['backup']
    if not isinstance(name,str) or not re.fullmatch('app-backup[.][0-9a-f]{32}',name):
        raise ValueError('Invalid recovery record')
    return p.child(backup_parent(root,record.get('backup_version')),name)/'app'


def recover(root,service):
    log=p.read(root/PENDING)
    if log.get('operation')=='user-restore':
        raise ValueError('Run installed user_backup.py --recover for data restoration')
    slot=backup_slot(root,log)
    app=root/'app'
    changes=switch_runtime.pending(root,slot.parent,log,identity,rollback=True)
    if changes:
        service.control('stop')
        for live,saved in changes:
            switch_runtime.transfer(live,saved,log,root,True)
            sync_dir(live.parent)
            sync_dir(saved.parent)
            sync_dir(root)
            sync_dir(slot.parent)
    service.control('start')
    service.verify(app)
    clear(root)


def preflight(root,service,source):
    """Read-only checks for a switch. Never write into a live application."""
    if (root/PENDING).exists() or (root/PENDING).is_symlink():
        raise RuntimeError('Pending operation. Use --recover')
    app=p.child(root,'app')
    backup=root/'backups'
    if backup.exists() or backup.is_symlink():
        p.child(root,'backups')
        if identity(app)[0]!=identity(backup)[0]:
            raise ValueError('Backup directory must share the application filesystem')
    if p.download_layout(app):
        p.download_dir(app)
        version=backup_version(p.read(p.release_file(app,'build_info.json'))['installer_version'])
        for path in (backup/'app',backup/'app'/version):
            if path.exists() or path.is_symlink():
                if path.resolve()!=path or not path.is_dir() or identity(path)[0]!=identity(app)[0]:
                    raise ValueError('Unsafe backup container')
    if not hasattr(ctypes.CDLL(None),'renameat2'):
        raise RuntimeError('Atomic directory exchange is unavailable')
    if source.resolve()==root.resolve() or source.resolve() in app.resolve().parents:
        raise ValueError('Unpack the kit outside the active installation')
    switch_runtime.validate(app)
    current=p.read(p.release_file(app,'build_info.json'))
    incoming=p.read(p.release_file(source,'build_info.json'))
    if not (source/'core/identities.json').is_file():
        raise ValueError('Missing portable component registry')
    if not (app/'core/identities.json').exists() and current.get('installer_version')!='0.3.0-dev':
        raise ValueError('Unsupported migration source')
    for path in ('printer_data/printer_data.py','printer_data/printer_stack.py','installer/recovery/printer_recovery.py',
                 'api/start_HTTP_server.py','api/http_server/routes.py','adapter/adapter_runtime.py',
                 'installer/legacy/legacy_context.py','installer/legacy/installer_decision.py',
                 'installer/legacy/compatibility.py','installer/legacy/manager_installer_cli.py',
                 'adapter/adapter_registry.py','core/runtime_paths.py','core/api_server.py','core/render_interface.py',
                 'api/card_management/manager_cards.py','core/web/index.html',
                 'core/web/app.css','core/web/app.js','installer/stage.py','uninstaller/cleanup.py'):
        if not (source/path).is_file() or (source/path).stat().st_size==0:
            raise ValueError('Missing or empty file: '+path)
    required=sum(f.stat().st_size for tree in (source,app) for f in c.files(tree))
    if p.external_storage(app):
        required += sum(f.stat().st_size for name in ('data','trash','backups','logs') for f in c.files(p.storage(app,name)))
    c.space(root,required)
    service.verify(app)
    c.idle()
    return {'current':current['installer_version'],'candidate':incoming['installer_version'],
            'free_mib':shutil.disk_usage(str(root)).free//1048576,
            'required_mib':(required+1048575)//1048576+8,'port':8088,'printer_idle':True}


def activate(root,service,prepare=stage.stage,upgrade=False):
    app=root/'app'
    old=identity(app)
    if (root/PENDING).exists() or (root/PENDING).is_symlink():
        raise RuntimeError('Pending operation. Use --recover')
    c.idle()
    service.verify(app)
    version=backup_version(p.read(p.release_file(app,'build_info.json'))['installer_version']) if p.download_layout(app) else None
    if version is not None:
        p.download_dir(app)
    backups=backup_parent(root,version,create=True)
    name='app-backup.'+uuid.uuid4().hex
    target=backups/name
    target.mkdir(mode=0o700)
    slot=target/'app'
    if old[0]!=target.stat().st_dev:
        raise ValueError('Backup directory must share the application filesystem')
    record=dict(backup=name,old=old,new=None)
    if upgrade:
        record['operation']='layout-upgrade'
    if version is not None:
        record['backup_version']=version
    sync_dir(backups)
    p.write(root/PENDING,record)
    sync_dir(root)
    try:
        service.control('stop')
        prepare(slot,app)
        if identity(app)!=old:
            raise RuntimeError('Application changed during staging')
        if upgrade:
            record['runtime']=switch_runtime.prepare_upgrade(app,slot,identity)
            record['download']=identity(target/'download')
        else:
            record['runtime']=switch_runtime.prepare(app,slot,identity)
        record['new']=identity(slot)
        if 'backups/components' in record['runtime']:
            sync_dir(target/'backups')
        sync_dir(target)
        sync_dir(root)
        p.write(root/PENDING,record)
        sync_dir(root)
        c.idle()
        for live,saved in switch_runtime.pending(root,target,record,identity,rollback=False):
            switch_runtime.transfer(live,saved,record,root,False)
            sync_dir(live.parent)
            sync_dir(saved.parent)
            sync_dir(target)
            sync_dir(root)
        service.control('start')
        service.verify(app)
    except BaseException:
        recover(root,service)
        raise
    clear(root)
    return slot


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check',action='store_true',help='Проверить без остановки службы и изменения файлов')
    action.add_argument('--activate',action='store_true')
    action.add_argument('--check-layout',action='store_true')
    action.add_argument('--upgrade-layout',action='store_true')
    action.add_argument('--recover',action='store_true')
    args=parser.parse_args()
    if HERE==WORKSPACE/'installer' or WORKSPACE/'app' in HERE.parents or WORKSPACE/'backups' in HERE.parents:
        parser.error('Use the separate unpacked kit')
    stage.require_kit()
    service=Service()
    fd=os.open(str(WORKSPACE),os.O_DIRECTORY|os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.check_layout or args.upgrade_layout:
            report=preflight(WORKSPACE,service,HERE.parent)
            switch_runtime.layout_check(WORKSPACE/'app')
            from clean import privileged
            privileged('check-helper' if args.check_layout else 'upgrade-helper')
            if args.check_layout:
                print(json.dumps(report,indent=2))
            else:
                print(activate(WORKSPACE,service,upgrade=True))
        elif args.check:
            print(json.dumps(preflight(WORKSPACE,service,HERE.parent),indent=2))
        elif args.recover:
            c.idle()
            recover(WORKSPACE,service)
        else:
            preflight(WORKSPACE,service,HERE.parent)
            # Even on the current layout, the candidate can require new exact
            # maintenance permissions. Use the same verified helper upgrade as
            # layout migration before replacing the application.
            from clean import privileged
            privileged('check-helper')
            privileged('upgrade-helper')
            print(activate(WORKSPACE,service))
    finally:
        os.close(fd)
