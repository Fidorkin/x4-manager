"""Transactional restoration of independently backed-up Manager data only."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid

import user_backup as b

c,p=b.c,b.p
PENDING='.x4-switch.json'
OPERATION='user-restore'
# Both releases use the same common data schema. Future releases must opt in.
SHARED_SCHEMA_1={'0.28.0-dev','0.29.0-dev','0.30.0-dev','0.31.0-dev','0.32.0-dev','0.32.1-dev'}


def sync_dir(path):
    fd=os.open(str(path),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def version(app):
    return p.read(p.release_file(app,'build_info.json'))['installer_version']


def plan_rows(manifest,current,installed):
    by_id={meta['id']:key for key,(_,meta,_) in current.items() if key!='shared'}
    result=[]
    for source,meta in sorted(manifest['groups'].items()):
        target='shared' if source=='shared' else by_id.get(meta['id'])
        if target is None:
            status='missing_component_or_data'
        elif source=='shared':
            previous=manifest['manager_version']
            status='ready' if previous==installed or {previous,installed}<=SHARED_SCHEMA_1 else 'incompatible_manager'
        else:
            status='ready' if current[target][1]==meta else 'incompatible_component_version'
        files=[v for name,v in manifest['files'].items() if name.startswith(source+'/')]
        result.append(dict(source=source,target=target,status=status,metadata=meta,
                           files=len(files),bytes=sum(v['size'] for v in files)))
    return result


def plan_token(manifest,rows):
    return hashlib.sha256(json.dumps([manifest,rows],sort_keys=True,ensure_ascii=False).encode("utf8")).hexdigest()


class PlanChanged(ValueError):
    pass


def plan(app,archive):
    with b.locked(app) as (_,device):
        with b.archive_open(archive) as src:
            _,manifest=b.inspect(src)
        before,_=b.snapshot(app,device)
        rows=plan_rows(manifest,before,version(app))
        return dict(manager_version=version(app),archive_version=manifest['manager_version'],
                    groups=rows,token=plan_token(manifest,rows))


def select(rows,requested):
    if requested is None:
        chosen=rows
    else:
        if not requested or len(set(requested))!=len(requested):
            raise ValueError('Select unique source groups')
        choices={row['source']:row for row in rows}
        if not set(requested)<=set(choices):
            raise ValueError('Unknown backup group')
        chosen=[choices[k] for k in sorted(requested)]
    if not chosen or any(row['status']!='ready' for row in chosen):
        raise ValueError('Selected groups are not all compatible; use --plan-restore and --select')
    return chosen


def extract(src,manifest,prefix,slot):
    slot.mkdir(mode=0o700)
    directories=sorted((name for name in manifest['directories'] if name.startswith(prefix+'/')),
                       key=lambda name:(name.count('/'),name))
    for name in directories:
        (slot/name[len(prefix)+1:]).mkdir(mode=0o700)
    for name,record in sorted(manifest['files'].items()):
        if not name.startswith(prefix+'/'):
            continue
        dest=slot/name[len(prefix)+1:]
        fd=os.open(str(dest),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        digest=hashlib.sha256()
        size=0
        with os.fdopen(fd,'wb') as stream,src.open(name) as incoming:
            for block in iter(lambda:incoming.read(b.CHUNK),b''):
                size+=len(block)
                if size>record['size']:
                    raise ValueError('Archive changed during extraction')
                digest.update(block)
                stream.write(block)
            if size!=record['size'] or digest.hexdigest()!=record['sha256']:
                raise ValueError('Archive changed during extraction')
            stream.flush()
            os.fsync(stream.fileno())
    for name in reversed(directories):
        sync_dir(slot/name[len(prefix)+1:])
    sync_dir(slot)


def identity(path,root,device):
    b.safe_dir(path,os.geteuid(),device)
    b.disk_scope(path,device,b.mountpoints(),root)
    st=path.stat()
    return [st.st_dev,st.st_ino]


def transaction_folder(root,device,token):
    if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{32}',token):
        raise ValueError('Invalid restore transaction')
    parent=b.safe_dir(root/'backups',os.geteuid(),device)
    parent=b.safe_dir(parent/'user',os.geteuid(),device,private=True)
    return b.safe_dir(parent/('.restore.'+token),os.geteuid(),device,private=True)


def pairs(app,root,device,record,rollback):
    if (set(record)!={'operation','transaction','app','safety_backup','rows'}
            or record['operation']!=OPERATION or record['app']!=identity(app,root,device)
            or not isinstance(record['rows'],list) or not 0<len(record['rows'])<=b.COUNT
            or not re.fullmatch(r'user-backup[.][a-f0-9]{32}[.]zip',record['safety_backup'])):
        raise ValueError('Invalid recovery journal')
    folder=transaction_folder(root,device,record['transaction'])
    current=b.sources(app)
    expected={f'slot-{i:04d}' for i in range(len(record['rows']))}
    if {entry.name for entry in folder.iterdir()}!=expected:
        raise ValueError('Restore staging directory changed')
    changes=[]
    seen=set()
    for i,row in enumerate(record['rows']):
        if set(row)!={'target','meta','old','new'} or row['target'] in seen:
            raise ValueError('Invalid restore target')
        seen.add(row['target'])
        live,meta=current[row['target']]
        if meta!=row['meta']:
            raise ValueError('Restore target identity or version changed')
        saved=folder/f'slot-{i:04d}'
        actual=identity(live,root,device),identity(saved,root,device)
        before=row['old'],row['new']
        if before[0]==before[1] or actual not in (before,before[::-1]):
            raise ValueError('Cannot identify old and new restore directories')
        if actual==(before[::-1] if rollback else before):
            changes.append((live,saved))
    return folder,changes[::-1] if rollback else changes


def exchange_all(changes,folder):
    for live,saved in changes:
        c.exchange(live,saved)
        sync_dir(live.parent)
        sync_dir(folder)


def clear(root):
    (root/PENDING).unlink()
    sync_dir(root)


def dispose(folder,root,device):
    # If cleanup fails after a committed transaction, report the retained path.
    try:
        b.safe_dir(folder,os.geteuid(),device,private=True)
        b.disk_scope(folder,device,b.mountpoints(),root)
        shutil.rmtree(str(folder))
        sync_dir(folder.parent)
        return None
    except (OSError,ValueError):
        return str(folder)


def recover_locked(app,root,device):
    record=p.read(root/PENDING)
    folder,changes=pairs(app,root,device,record,True)
    exchange_all(changes,folder)
    if pairs(app,root,device,record,True)[1]:
        raise ValueError('Rollback not complete; keep the recovery journal')
    clear(root)
    return dict(recovered=True,safety_backup=str(folder.parent/record['safety_backup']),
                retained_transaction=dispose(folder,root,device))


def recover(app):
    with b.locked(app,recover=True) as (root,device):
        c.idle()
        return recover_locked(app,root,device)


def restore(app,archive,requested=None,expected_plan=None):
    with b.locked(app) as (root,device):
        c.idle()
        before,total=b.snapshot(app,device)
        folder=None
        committed=False
        safety=None
        try:
            with b.archive_open(archive) as src:
                _,manifest=b.inspect(src)
                planned=plan_rows(manifest,before,version(app))
                if expected_plan is not None and expected_plan!=plan_token(manifest,planned):
                    raise PlanChanged('Backup or restore plan changed')
                chosen=select(planned,requested)
                b.c.space(root,total+sum(row['bytes'] for row in chosen)+2*b.META_LIMIT+b.COUNT*2048)
                safety=b.create_locked(app,root,device)['path']
                parent=b.backup_folder(root,device)
                token=uuid.uuid4().hex
                folder=parent/('.restore.'+token)
                folder.mkdir(mode=0o700)
                rows=[]
                for i,row in enumerate(chosen):
                    live,meta,_=before[row['target']]
                    saved=folder/f'slot-{i:04d}'
                    extract(src,manifest,row['source'],saved)
                    rows.append(dict(target=row['target'],meta=meta,old=identity(live,root,device),
                                     new=identity(saved,root,device)))
                sync_dir(folder)
                sync_dir(parent)
            if b.snapshot(app,device)!=(before,total):
                raise ValueError('User data changed during restore preparation')
            c.idle()
            record=dict(operation=OPERATION,transaction=token,app=identity(app,root,device),
                        safety_backup=Path(safety).name,rows=rows)
            if len(json.dumps(record,ensure_ascii=False,indent=2).encode('utf8'))>1000000:
                raise ValueError('Restore journal limit')
            _,changes=pairs(app,root,device,record,False)
            if len(changes)!=len(rows):
                raise ValueError('Restore destinations changed before journal creation')
            p.write(root/PENDING,record)
            sync_dir(root)
            try:
                exchange_all(changes,folder)
                if pairs(app,root,device,record,False)[1]:
                    raise ValueError('Restore not complete')
            except BaseException:
                # A pending record survives if recovery itself fails.
                recover_locked(app,root,device)
                raise
            try:
                clear(root)
            except BaseException:
                if (root/PENDING).exists():
                    recover_locked(app,root,device)
                else:
                    # Directory sync failed after unlink. Preserve both the safety
                    # archive and the old directories rather than discarding them.
                    committed=True
                    raise RuntimeError('Check restored data; retained transaction: '+str(folder))
                raise
            committed=True
            return dict(restored=len(rows),safety_backup=safety,
                        retained_transaction=dispose(folder,root,device))
        finally:
            if folder is not None and not committed and folder.exists() and not (root/PENDING).exists():
                dispose(folder,root,device)

