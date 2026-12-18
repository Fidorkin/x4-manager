"""Plan and recover versioned directory exchanges using filesystem identities."""
import hashlib

import portable as p
from place_runtime import DIRECTORIES, split


def validate(app):
    if not (app/'.split_runtime').is_file():
        return
    expected = p.read(app/'core/runtime_files.json')
    actual = {}
    from components import files
    for name in DIRECTORIES:
        for path in files(p.child(app.parent,name)):
            actual[path.relative_to(app.parent).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected != actual:
        raise ValueError('Review changed API or adapter files before switching')


def prepare(app, slot, identity):
    if not (app/'.split_runtime').is_file():
        return {}
    validate(app)
    split(slot)
    validate(slot)
    return {name:dict(old=identity(app.parent/name),new=identity(slot.parent/name))
            for name in DIRECTORIES}


def pending(root, backup, record, identity, rollback):
    others = record.get('runtime',{})
    if others and set(others)!=set(DIRECTORIES):
        raise ValueError('Invalid runtime directory record')
    order = list(DIRECTORIES) if others else []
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
