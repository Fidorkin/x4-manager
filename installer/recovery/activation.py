"""Transactional online activation for the current split workspace (Linux).

The caller holds the shared workspace lock, runs outside Manager's service and
supplies the narrowly scoped service controller. No root calls are made here.
"""
import json
from pathlib import Path
import re
import shutil
import sys
import subprocess
import uuid

from installer.verification import manifest as m
from installer.installation.candidate import target_path
from installer.recovery.fs_ops import identity,rename,sync_dir,sync_tree,checked_tree,copy_file
from installer.verification.local_inventory import Inventory,plan,safe_path,file_hash,read_json
from installer.state.operation_state import atomic_json
from installer.migration.preserve import merge
from installer.verification.maintenance_inventory import RECEIPT, receipt
from installer.downloader.transport import check_now,require_online

MARKER='printer_data\nservices\nstate\nstorage\ndownload\n'
CODE=('api','adapter','printer_data','installer','uninstaller')
RETIRED='updater'
STORAGE=('data','logs','temp','trash','backups/components')
SWITCH=CODE+('app',)
JOURNAL='.x4-switch.json'
OPERATION='online-update-v1'
STATE_FILES={'.server-mode':'installer','.uninstall-client':'uninstaller'}
RESERVE=8*1024*1024


class RecoveryRequired(RuntimeError):pass


def boundary(online,guard):
    require_online(online);check_now(guard)


def strict_folder(root,name):
    path=safe_path(root,name)
    if identity(path) is None:raise ValueError('missing_directory: '+name)
    return path


def verify_factory(candidate,catalog,guard):
    """Reject every unexpected file, not just bad known hashes, before staging."""
    rows=m.validate(catalog);expected={}
    for row in rows.values():
        for name,value in row['files'].items():
            target=target_path(row,candidate,name)
            expected[target.relative_to(candidate).as_posix()]=value
    expected['manager-cards.json']=expected['core/online_manager_cards_seed.json']
    expected['.server-mode']=m.digest(b'offline')
    found=set()
    for path,isdir in checked_tree(candidate,guard):
        if isdir:continue
        name=path.relative_to(candidate).as_posix()
        if name not in expected or file_hash(path,m.MAX_RELEASE,guard)!=expected[name]:
            raise ValueError('candidate_not_verified: '+name)
        found.add(name)
    if found!=set(expected):raise ValueError('candidate_incomplete')
    for name in ('data','backups','temp','logs','trash'):
        folder=strict_folder(candidate,name)
        if any(folder.iterdir()):raise ValueError('candidate_storage_not_empty')
    info=read_json(candidate/'installer/build_info.json')
    if (info.get('installer_version')!=rows['x4.installer']['version'] or info.get('core_version')!=rows['x4.core']['version'] or
            info.get('api_version')!=rows['x4.api']['version']):
        raise ValueError('candidate_version_mismatch')
    return info


def validate_registry(slot,guard):
    """Use only the verified candidate registry, never import a damaged live core."""
    check_now(guard)
    script='''import sys, pathlib, ast
root=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(root/'app/core'))
import portable as p
source=(root/'api/card_management/manager_cards.py').read_text(encoding='utf8')
for stmt in ast.parse(source).body:
 if isinstance(stmt,ast.Assign) and isinstance(stmt.targets[0],ast.Name) and stmt.targets[0].id=='BUILTIN_HASHES':
  hashes=ast.literal_eval(stmt.value);break
else:raise ValueError('Missing renderer checksums')
mods,cards,parts,errors=p.snapshot(root/'app',hashes,initialize=False)
if errors or not all(n in mods for n in ('home','settings')):raise ValueError('Invalid registry: '+str(errors))
'''
    subprocess.run([sys.executable,'-I','-B','-c',script,str(slot)],check=True,timeout=35,cwd=str(slot))
    check_now(guard)


def backup_home(root):
    backups=strict_folder(root,'backups')
    path=backups/'online'
    if not path.exists() and not path.is_symlink():path.mkdir(mode=0o700);sync_dir(backups)
    if identity(path)[0]!=identity(root)[0]:raise ValueError('backup_filesystem_mismatch')
    return path


def new_slot(root):
    home=backup_home(root);slot=home/('online-backup.'+uuid.uuid4().hex)
    slot.mkdir(mode=0o700);sync_dir(home);return slot


def slot_from(root,record):
    name=record.get('backup')
    if not isinstance(name,str) or not re.fullmatch(r'online-backup\.[a-f0-9]{32}',name):
        raise RecoveryRequired('invalid_backup_slot')
    slot=safe_path(root,'backups/online/'+name)
    if identity(slot) is None or identity(slot)[0]!=identity(root)[0]:raise RecoveryRequired('missing_backup_slot')
    return slot


def read_record(root):
    path=safe_path(root,JOURNAL);record=read_json(path)
    if not isinstance(record,dict) or record.get('operation')!=OPERATION:
        raise RecoveryRequired('different_pending_operation')
    if set(record)!={'operation','backup','old','new','runtime','old_info','new_info'}:
        raise RecoveryRequired('invalid_switch_record')
    def valid(value,missing=False):
        return (value is None and missing or isinstance(value,list) and len(value)==2 and
                all(type(x) is int and x>=0 for x in value) and value[0]==identity(root)[0])
    if not valid(record['old']) or not valid(record['new'],True):raise RecoveryRequired('invalid_switch_identity')
    if record['new'] is None:
        if record['runtime']!={}:raise RecoveryRequired('invalid_unprepared_record')
    else:
        if not isinstance(record['runtime'],dict) or set(record['runtime']) not in (set(CODE+STORAGE),set(CODE+STORAGE+(RETIRED,))):
            raise RecoveryRequired('invalid_switch_layout')
        for name,pair in record['runtime'].items():
            if not isinstance(pair,dict) or set(pair)!={'old','new'} or not valid(pair['old'],name in CODE) or not valid(pair['new'],name==RETIRED):
                raise RecoveryRequired('invalid_switch_identity')
            if name in STORAGE and pair['old']!=pair['new']:raise RecoveryRequired('storage_must_not_move')
    return record


def pairs(record):
    return dict(record['runtime'],app={'old':record['old'],'new':record['new']})


def changes(root,slot,record,rollback):
    """Infer progress from actual inode identities, not a possibly stale counter."""
    if record['new'] is None:
        if identity(root/'app')!=record['old']:raise RecoveryRequired('old_application_changed')
        return []
    pending=[];mapping=pairs(record)
    for name in STORAGE:
        if identity(safe_path(root,name))!=mapping[name]['old']:raise RecoveryRequired('personal_storage_changed')
    for name in CODE+((RETIRED,) if RETIRED in mapping else ())+('app',):
        live=safe_path(root,name);saved=safe_path(slot,name);pair=mapping[name]
        actual=(identity(live),identity(saved));before=(pair['old'],pair['new'])
        if actual not in (before,before[::-1]):raise RecoveryRequired('switch_identity_mismatch: '+name)
        if actual==(before[::-1] if rollback else before):pending.append((live,saved))
    return pending[::-1] if rollback else pending


def transfer(live,saved):
    a,b=identity(live),identity(saved)
    if a is None and b is not None:rename(saved,live)
    elif b is None and a is not None:rename(live,saved)
    elif a is not None and b is not None:rename(live,saved,exchange=True)
    else:raise RecoveryRequired('missing_both_switch_directories')


def clear(root):
    (root/JOURNAL).unlink();sync_dir(root)


def recover(root,service,report=lambda *a:None,prestart=False):
    """Only roll back an interrupted transaction. No download or forward install.

    This is also the emergency path if printing starts during switching. Once
    mixed files exist, restoring the coherent old tree is the safe boundary.
    """
    root=Path(root).absolute();record=read_record(root);slot=slot_from(root,record)
    pending=changes(root,slot,record,True)
    try:report('rollback',None)
    except (OSError,ValueError,TypeError):pass
    # Stop Manager if it was restarted after a power cut or health check.
    if pending and not prestart:service.control('rollback-stop')
    for live,saved in pending:transfer(live,saved)
    if changes(root,slot,record,True):raise RecoveryRequired('rollback_incomplete')
    # Restore the previous file tree even if it was already damaged before repair.
    # Do not keep a stale journal merely because the previous version is broken.
    try:
        if not prestart:
            service.control('rollback-start')
            if record['old_info'] is not None:service.verify(root/'app',record['old_info'])
    except Exception:
        clear(root)
        raise RecoveryRequired('previous_files_restored_but_service_unhealthy')
    clear(root)
    # Saved folder now contains only the failed candidate; personal live files are untouched.
    shutil.rmtree(slot);sync_dir(slot.parent)
    try:report('rolled_back',None)
    except (OSError,ValueError,TypeError):pass


def preflight(root,candidate,catalog,online,guard):
    boundary(online,guard)
    inv=Inventory(root)
    if not inv.exists:raise ValueError('existing_installation_required')
    if safe_path(root,'app/.split_runtime').read_text()!=MARKER:raise ValueError('unsupported_activation_layout')
    if (root/JOURNAL).exists() or (root/JOURNAL).is_symlink():raise RecoveryRequired('pending_switch')
    if candidate.parent!=strict_folder(root,'temp') or candidate.resolve()!=candidate:
        raise ValueError('candidate_outside_staging_area')
    if identity(candidate)[0]!=identity(root)[0]:raise ValueError('candidate_filesystem_mismatch')
    for name in STORAGE:strict_folder(root,name)
    for name in CODE+(RETIRED,):
        path=safe_path(root,name)
        if identity(path) is not None and identity(path)[0]!=identity(root)[0]:raise ValueError('component_filesystem_mismatch')
    if any(x['state']=='newer' for x in plan(catalog,inv,guard)):raise ValueError('newer_component_present')
    info=verify_factory(candidate,catalog,guard)
    # Keep original app and all external data in place; only staging copies user data inside app.
    size=sum(path.stat().st_size for path,isdir in checked_tree(root/'app',guard) if not isdir)
    size+=sum(path.stat().st_size for path,isdir in checked_tree(candidate,guard) if not isdir)
    if shutil.disk_usage(str(root)).free<size+RESERVE:raise OSError('insufficient_free_space')
    try:old_info=read_json(safe_path(root,'installer/build_info.json'))
    except (OSError,ValueError,TypeError):old_info=None
    return old_info,info


def prepare_slot(root,slot,catalog,guard):
    app=slot/'app'
    merge(root/'app',app,catalog,guard)
    # Local state and user data remain on their original sides of the split.
    for name in CODE:rename(app/name,slot/name)
    for name in ('data','logs','temp','trash','backups'):(app/name).rmdir()
    (app/'.server-mode').unlink()
    for filename,owner in STATE_FILES.items():
        old_owner=RETIRED if filename=='.server-mode' and safe_path(root,RETIRED).is_dir() else owner
        old=safe_path(root,old_owner+'/'+filename)
        if old.exists():copy_file(old,slot/owner/filename,guard)
    secret=safe_path(root,'app/.maintenance-password')
    if secret.exists():copy_file(secret,app/'.maintenance-password',guard)
    (app/'.split_runtime').write_text(MARKER)
    atomic_json(app/RECEIPT,receipt(catalog))
    validate_registry(slot,guard)
    sync_tree(slot,guard)


def activate(root,candidate,catalog,service,online,guard,report=lambda *a:None):
    """Prepare, switch, test, commit or roll back. Requires the shared lock.

    Code directories are exchanged atomically on one filesystem; user storage
    directories are never copied or replaced. A durable journal gates API startup.
    """
    root=Path(root).absolute();candidate=Path(candidate).absolute()
    old_info,new_info=preflight(root,candidate,catalog,online,guard)
    boundary(online,guard)
    slot=new_slot(root)
    record=dict(operation=OPERATION,backup=slot.name,old=identity(root/'app'),new=None,
                runtime={},old_info=old_info,new_info=new_info)
    try:
        rename(candidate,slot/'app')
        atomic_json(root/JOURNAL,record)
    except BaseException:
        # Never discard a possibly recorded transaction.
        if not (root/JOURNAL).exists():shutil.rmtree(slot);sync_dir(slot.parent)
        raise
    try:
        boundary(online,guard);report('stopping_manager',None);service.control('stop')
        boundary(online,guard);report('preserving_data',None)
        prepare_slot(root,slot,catalog,guard)
        record['new']=identity(slot/'app')
        record['runtime']={name:dict(old=identity(safe_path(root,name)),new=identity(safe_path(slot,name))) for name in CODE}
        if identity(safe_path(root,RETIRED)) is not None:
            record['runtime'][RETIRED]=dict(old=identity(safe_path(root,RETIRED)),new=None)
        record['runtime'].update({name:dict(old=identity(safe_path(root,name)),new=identity(safe_path(root,name))) for name in STORAGE})
        atomic_json(root/JOURNAL,record)
        for live,saved in changes(root,slot,record,False):
            boundary(online,guard);report('switching',live.name);transfer(live,saved)
        if changes(root,slot,record,False):raise RecoveryRequired('switch_not_complete')
        boundary(online,guard);report('starting_manager',None);service.control('start')
        report('health_check',None);service.verify(root/'app',new_info)
        boundary(online,guard)
        # Seal the previous runtime before committing. A write failure must still roll back.
        atomic_json(slot/'receipt.json',{'operation':OPERATION,'version':old_info.get('installer_version') if isinstance(old_info,dict) else None,
                                        'active_release':catalog['release'],'previous':record['old']})
        boundary(online,guard)
    except BaseException:
        recover(root,service,report)
        raise
    clear(root)
    # The slot now contains the previous runtime, not a second copy of shared data.
    try:report('committed',None)
    except (OSError,ValueError,TypeError):pass
    return slot
