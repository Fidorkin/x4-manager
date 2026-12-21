"""Plan and recover versioned directory exchanges using filesystem identities."""
import hashlib

import portable as p
from installer.installation.place_runtime import DIRECTORIES, DIAGNOSTIC_LAYOUT, LEGACY, SERVICE_DIRECTORIES, STORAGE_LAYOUT, placed, split


def validate(app,check_download=True):
    directories = placed(app)
    if not directories:
        return
    expected = p.read(app/'core/runtime_files.json')
    actual = {}
    from components import files
    for name in LEGACY:
        for path in files(p.child(app.parent,name)):
            actual[path.relative_to(app.parent).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected != actual:
        raise ValueError('Review changed API or adapter files before switching')
    diagnostic_manifest = app/'core/printer_data_files.json'
    if diagnostic_manifest.is_file():
        base = app.parent if 'printer_data' in directories else app
        diagnostic = {path.relative_to(base).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in files(p.child(base,'printer_data'))}
        if p.read(diagnostic_manifest)!=diagnostic:
            raise ValueError('Review changed diagnostic files before switching')
    elif 'printer_data' in directories:
        raise ValueError('Missing diagnostic runtime manifest')

    manifest = app/'core/service_files.json'
    if manifest.is_file():
        base = app.parent if 'installer' in directories else app
        state={p.state_file(app,name) for name in p.STATE_FILES} if p.state_layout(app) else set()
        actual = {path.relative_to(base).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
                  for name in (SERVICE_DIRECTORIES+('updater',) if (base/'updater').is_dir() else SERVICE_DIRECTORIES) for path in files(p.child(base,name)) if path not in state}
        if p.read(manifest)!=actual:
            raise ValueError('Review changed service files before switching')
    elif 'installer' in directories:
        raise ValueError('Missing service file manifest')

    if check_download and p.download_layout(app):
        p.download_dir(app)
    if p.external_storage(app):
        for name in p.STORAGE_NAMES:
            storage=p.storage(app,name)
            if storage.resolve()!=storage or storage.stat().st_dev!=app.stat().st_dev:
                raise ValueError('Unsafe or off-filesystem storage: '+name)


def prepare(app, slot, identity):
    directories = placed(app)
    if not directories:
        return {}
    validate(app)
    split(slot,directories,relocate_state=p.state_layout(app),downloads=p.download_layout(app),create_download=False)
    validate(slot,check_download=False)
    return {name:dict(old=identity(app.parent/name),new=identity(slot.parent/name))
            for name in directories}


def pending(root, backup, record, identity, rollback):
    others = record.get('runtime',{})
    if others and set(others) not in (set(LEGACY),set(DIAGNOSTIC_LAYOUT),set(DIRECTORIES),set(STORAGE_LAYOUT)):
        raise ValueError('Invalid runtime directory record')
    order = [name for name in STORAGE_LAYOUT if name in others]
    upgrading=record.get('operation')=='layout-upgrade'
    if upgrading and record['new'] is not None:
        if set(others)!=set(STORAGE_LAYOUT):
            raise ValueError('Incomplete layout upgrade')
        order.append('download')
    order.append('app')
    result = []
    for name in order:
        pair = record if name=='app' else dict(old=None,new=record['download']) if name=='download' else others[name]
        live, saved = root/name, backup/name
        if name=='backups/components':
            p.child(root,'backups')
            p.child(backup,'backups')
        if upgrading and pair['old'] is None and name!='app':
            present=[path for path in (live,saved) if path.exists() or path.is_symlink()]
            if len(present)!=1 or identity(present[0])!=pair['new']:
                raise RuntimeError('Cannot identify migrated directory: '+name)
            if present[0]==(live if rollback else saved):
                result.append((live,saved))
            continue
        current = identity(live)
        if current==pair['old'] and rollback and pair['new'] is None:
            continue
        actual = current,identity(saved)
        before = pair['old'],pair['new']
        if actual not in (before,before[::-1]):
            raise RuntimeError('Cannot identify '+name+' during switch')
        if actual == (before[::-1] if rollback else before):
            result.append((live,saved))
    return result[::-1] if rollback else result


def layout_check(app):
    """Reject collisions before stopping the service, including dangling links."""
    current=placed(app)
    if p.download_layout(app):
        raise ValueError('Layout already current. Use --activate')
    validate(app)
    for name in STORAGE_LAYOUT+('download',):
        if name not in current:
            path=app.parent/name
            if path.exists() or path.is_symlink():
                raise FileExistsError(str(path))


def prepare_upgrade(app,slot,identity):
    layout_check(app)
    current=placed(app)
    split(slot)
    validate(slot)
    return {name:dict(old=identity(app.parent/name) if name in current else None,
                      new=identity(slot.parent/name)) for name in STORAGE_LAYOUT}


def transfer(live,saved,record,root,rollback):
    from components import exchange,place
    name=live.relative_to(root).as_posix()
    if name=='download' or (name!='app' and record['runtime'][name]['old'] is None):
        source,target=(live,saved) if rollback else (saved,live)
        place(source,target)
    else:
        exchange(live,saved)
