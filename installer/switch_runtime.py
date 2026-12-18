"""Plan and recover versioned directory exchanges using filesystem identities."""
import hashlib

import portable as p
from place_runtime import DIRECTORIES, DIAGNOSTIC_LAYOUT, LEGACY, SERVICE_DIRECTORIES, STORAGE_LAYOUT, placed, split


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
                  for name in SERVICE_DIRECTORIES for path in files(p.child(base,name)) if path not in state}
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
    order.append('app')
    result = []
    for name in order:
        pair = record if name=='app' else others[name]
        live, saved = root/name, backup/name
        if name=='backups/components':
            p.child(root,'backups')
            p.child(backup,'backups')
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
