"""Release policy for a trusted catalog. Local requests cannot grant developer access."""
import json
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import components as c


def permitted(status, mode, authorized=False, bench=False):
    if mode not in ('standard','tester','developer'):
        return False
    if mode == 'developer' and not authorized:
        return False
    if status in ('current','archived'):
        return True
    if status == 'test':
        return mode in ('tester','developer')
    if status == 'development':
        return mode == 'developer'
    return status == 'blocked' and mode == 'developer' and bench


def apply(app, target, package, release, mode='standard', authorized=False, bench=False, progress=None):
    if not permitted(release['status'],mode,authorized,bench):
        raise PermissionError('Release unavailable')
    if not re.fullmatch('[a-f0-9]{64}',release['sha256']):
        raise ValueError('Missing checksum')
    _,kind,info = c.folder_for(app,target)
    if kind!='extension' or release['id']!=info['id']:
        raise ValueError('Unexpected release')
    with tempfile.TemporaryDirectory(dir=str(c.p.storage(app,'temp'))) as tmp:
        copy = Path(tmp)/'release.zip'
        if package.stat().st_size>c.LIMIT:
            raise ValueError('Package limit')
        copy.write_bytes(package.read_bytes())
        if c.checksum(copy)!=release['sha256']:
            raise ValueError('Checksum mismatch')
        with c.zipfile.ZipFile(str(copy)) as src:
            if src.getinfo('extension.json').file_size>65536:
                raise ValueError('Invalid manifest')
            manifest = json.loads(src.read('extension.json'))
            if (manifest['version'],manifest['id']) != (release['version'],release['id']):
                raise ValueError('Unexpected manifest')
        if progress:
            c.install(app,copy,target,True,expected=release['sha256'],progress=progress)
        else:
            c.install(app,copy,target,True,expected=release['sha256'])
