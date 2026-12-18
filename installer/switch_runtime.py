"""Plan and recover versioned directory exchanges using filesystem identities."""
import hashlib

import portable as p
from place_runtime import DIRECTORIES, LEGACY, placed, split


def validate(app):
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


def prepare(app, slot, identity):
    directories = placed(app)
    if not directories:
        return {}
    validate(app)
    split(slot,directories)
    validate(slot)
    return {name:dict(old=identity(app.parent/name),new=identity(slot.parent/name))
            for name in directories}


def pending(root, backup, record, identity, rollback):
    others = record.get('runtime',{})
    if others and set(others) not in (set(LEGACY),set(DIRECTORIES)):
        raise ValueError('Invalid runtime directory record')
    order = [name for name in DIRECTORIES if name in others]
    order.append('app')
    result = []
    for name in order:
        pair = record if name=='app' else others[name]
        live, saved = root/name, backup/name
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
