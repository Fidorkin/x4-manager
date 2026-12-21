"""Reference-based migration from the pinned 0.3.0-dev legacy layout.

Only the build may create the reference from the verified original kit. A
migration never executes or trusts a reference supplied by the old install.
"""
import hashlib
import json
from pathlib import Path
import re


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(modules):
    result = {}
    for manifest in sorted(modules.glob('*/*/extension.json')):
        folder = manifest.parent
        meta = read(manifest)
        result[meta['id']] = {
            'manifest': meta,
            'assets': {f.name: digest(f) for f in sorted(folder.iterdir())
                       if f.is_file() and f.name not in ('extension.json','.defaults.json')},
            'locales': {f.name: read(f) for f in sorted((folder/'locales').glob('*.json'))},
        }
    return result


def version(value):
    match = re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(dev|test|rc)(?:[.-]([0-9]+))?)?',value)
    if not match:
        raise ValueError('Unknown legacy version: '+value)
    return tuple(map(int,match.groups()[:3]))+({'dev':0,'test':1,'rc':2,None:3}[match[4]],int(match[5] or 0))


def verified_reference(folder, old, target, reference):
    key = old['id']
    expected = reference.get(key)
    manifest = dict(old)
    disabled = manifest.pop('disabled',False)
    if (type(disabled) is not bool or not expected or manifest != expected['manifest']
            or version(target['version']) <= version(old['version'])):
        raise ValueError('Legacy release differs from the kit: '+key)
    for name, checksum in expected['assets'].items():
        file = folder/name
        if file.is_symlink() or not file.is_file() or digest(file) != checksum:
            raise ValueError('Review modified files: '+str(file))
    return expected, disabled


def translated(old, baseline, incoming):
    """Preserve user's manual additions/changes, not obsolete factory strings."""
    result = dict(incoming)
    for key, value in old.items():
        if key in baseline and baseline[key] == value:
            continue
        if isinstance(value,dict) and isinstance(baseline.get(key),dict):
            stock = incoming.get(key,{})
            if isinstance(stock,dict):
                result[key] = translated(value,baseline[key],stock)
                continue
        result[key] = value
    return result
