"""Activate only explicitly selected packages, using the existing durable switch journal."""
import json
from pathlib import Path
import shutil
import tempfile

from installer.verification import manifest as m
from installer.verification.local_inventory import Inventory, safe_path, read_json, file_hash
from installer.verification.maintenance_inventory import RECEIPT, receipt
from installer.installation.candidate import extract, target_path
from installer.downloader.transport import fetch_package, check_now, require_online
from installer.migration.overrides import Overrides, RECEIPT as OVERRIDES, FACTORY
from installer.migration.preserve import preserve_languages
from installer.recovery import activation as a
from installer.recovery.fs_ops import copy_file, copy_tree, checked_tree, identity, sync_tree, sync_dir
from installer.state.operation_state import atomic_json


def path_for(inv,row,name):
    folder=inv.folder(row)
    if row['id']=='x4.core':folder=inv.app
    return (folder/Path(name)).relative_to(inv.root)


def apply(root,catalog,order,aliases,previous,service,online,guard,report=lambda *a:None,download=fetch_package):
    """Selected ZIPs are verified before stopping Manager; untouched bytes copied as-is."""
    root=Path(root).absolute();inv=Inventory(root);rows=m.validate(catalog)
    old_catalogs={c['release']:m.validate(c) for c in previous['catalogs']}
    old={uid:old_catalogs[release][uid] for uid,release in previous['sources'].items()}
    if not inv.exists or safe_path(root,'app/.split_runtime').read_text()!=a.MARKER:raise ValueError('unsupported_activation_layout')
    if (root/a.JOURNAL).exists() or (root/a.JOURNAL).is_symlink():raise ValueError('pending_switch')
    if safe_path(root,'updater').exists():raise ValueError('legacy_layout_requires_putty')
    for name in a.STORAGE+('app',):a.strict_folder(root,name)
    for name in a.CODE:
        live=safe_path(root,name)
        if identity(live) is None and not any(rows[uid]['root']==name for uid in order):raise ValueError('missing_unselected_component')
        if identity(live) is not None and identity(live)[0]!=identity(root)[0]:raise ValueError('component_filesystem_mismatch')
    a.boundary(online,guard)
    total=sum(p.stat().st_size for name in a.CODE+('app',) if (root/name).is_dir() for p,isdir in checked_tree(root/name,guard) if not isdir)
    required=total+sum(rows[uid]['size']+rows[uid]['unpacked_size'] for uid in order)+a.RESERVE
    if shutil.disk_usage(str(root)).free<required:raise OSError('insufficient_free_space')
    old_info=read_json(safe_path(root,'installer/build_info.json'))
    with tempfile.TemporaryDirectory(dir=str(safe_path(root,'download')),prefix='.selected-') as downloads, tempfile.TemporaryDirectory(dir=str(safe_path(root,'temp')),prefix='.selected-') as temp:
        factory=Path(temp)/'factory';factory.mkdir()
        for uid in order:
            row=rows[uid];a.boundary(online,guard);report('download',uid)
            archive=Path(downloads)/'component.zip'
            download(row,archive,online,guard);report('verify',uid)
            extract(row,archive,factory,guard);archive.unlink()
        a.boundary(online,guard)
        slot=a.new_slot(root)
        record=dict(operation=a.OPERATION,backup=slot.name,old=identity(root/'app'),new=None,runtime={},old_info=old_info,new_info=old_info)
        try:atomic_json(root/a.JOURNAL,record)
        except BaseException:
            if not (root/a.JOURNAL).exists():shutil.rmtree(slot);sync_dir(slot.parent)
            raise
        try:
            a.boundary(online,guard);report('stopping_manager',None);service.control('stop')
            report('preserving_data',None)
            for name in a.CODE+('app',):
                if (root/name).is_dir():copy_tree(root/name,slot/name,guard)
                else:(slot/name).mkdir()
            try:entries=read_json(safe_path(slot/'app',OVERRIDES))
            except (OSError,ValueError,TypeError):entries={}
            if not isinstance(entries,dict):raise ValueError('invalid_override_receipt')
            overrides=Overrides(slot/'app')
            overrides.entries={k:v for k,v in entries.items() if k.split('/',1)[0] not in order}
            for uid in order:
                row=rows[uid];prior=old.get(uid)
                folder=inv.folder(row)
                rel=folder.relative_to(root)
                staged=safe_path(slot,rel)
                staged.mkdir(parents=True,exist_ok=True)
                registered=safe_path(slot/'app',FACTORY+'/'+uid)
                if registered.is_dir():shutil.rmtree(registered)
                # Remove only owned immutable files; preserve data, other components and translations.
                for name in set(prior['files'] if prior else ())|set(row['files']):
                    guard()
                    target=safe_path(slot,path_for(inv,row,name))
                    if target.is_file():target.unlink()
                    elif target.exists():raise ValueError('component_file_collision')
                for name,checksum in row['files'].items():
                    source=target_path(row,factory,name)
                    target=safe_path(slot,path_for(inv,row,name))
                    copy_file(source,target,guard)
                    if file_hash(target,row['unpacked_size'],guard)!=checksum:raise ValueError('selected_checksum_mismatch')
                if uid.startswith(('x4.module.','x4.extension.')) and folder.is_dir():
                    # Preserve user language edits against verified factory defaults.
                    # Unknown translations were copied with the original tree.
                    preserve_languages(uid,folder,staged,overrides,guard,root/'app')
                if uid=='x4.core':
                    preserve_languages(uid,root/'app/core',slot/'app/core',overrides,guard,root/'app')
            overrides.finish()
            if not overrides.entries and (slot/'app'/OVERRIDES).exists():(slot/'app'/OVERRIDES).unlink()
            atomic_json(slot/'app'/RECEIPT,receipt(catalog,previous,order+aliases))
            new_info=read_json(safe_path(slot,'installer/build_info.json'))
            expected=dict(old_info)
            for uid,key in (('x4.installer','installer_version'),('x4.core','core_version'),('x4.api','api_version')):
                if uid in order:expected[key]=rows[uid]['version']
            if any(new_info.get(k)!=expected.get(k) for k in ('installer_version','core_version','api_version')):
                raise ValueError('candidate_version_mismatch')
            a.validate_registry(slot,guard);sync_tree(slot,guard)
            record['new']=identity(slot/'app');record['new_info']=new_info
            record['runtime']={name:dict(old=identity(safe_path(root,name)),new=identity(safe_path(slot,name))) for name in a.CODE}
            record['runtime'].update({name:dict(old=identity(safe_path(root,name)),new=identity(safe_path(root,name))) for name in a.STORAGE})
            atomic_json(root/a.JOURNAL,record)
            for live,saved in a.changes(root,slot,record,False):
                a.boundary(online,guard);report('switching',live.name);a.transfer(live,saved)
            if a.changes(root,slot,record,False):raise a.RecoveryRequired('switch_not_complete')
            a.boundary(online,guard);report('starting_manager',None);service.control('start')
            report('health_check',None);service.verify(root/'app',new_info)
            a.boundary(online,guard)
            atomic_json(slot/'receipt.json',{'operation':a.OPERATION,'version':old_info['installer_version'],
                                            'active_release':new_info['installer_version'],'previous':record['old']})
            a.boundary(online,guard)
        except BaseException:
            a.recover(root,service,report);raise
        a.clear(root)
        report('committed',None)
        return slot
