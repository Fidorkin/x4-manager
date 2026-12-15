"""Read-only local checks for a development distribution. Nothing is extracted."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile


def digest(path):
    result=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(131072),b''):
            result.update(chunk)
    return result.hexdigest()


def index(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>4194304:
        raise ValueError('Missing or invalid catalog: '+str(path))
    rows=json.loads(path.read_text(encoding='utf8'))
    if not isinstance(rows,list) or not rows:
        raise ValueError('Expected a non-empty catalog')
    known={}
    for row in rows:
        uid,version,sha=row['id'],row['version'],row['sha256']
        if (not re.fullmatch(r'(?:x4|local)[.][a-z0-9][a-z0-9.-]*',uid)
                or not re.fullmatch(r'\d+[.]\d+[.]\d+(?:-[a-z0-9.-]+)?',version)
                or not re.fullmatch('[a-f0-9]{64}',sha)
                or row['filename']!=uid+'-'+version+'.zip' or (uid,version) in known):
            raise ValueError('Invalid or duplicate catalog entry')
        known[uid,version]=sha
    return known


def verify(root,previous=()):
    catalog=index(root/'catalog.json')
    required={'x4.manager','x4.installer','x4.uninstaller','x4.updater','x4.module.home','x4.module.settings'}
    ids={uid for uid,_ in catalog}
    if not required<=ids or len(ids)!=len(catalog):
        raise ValueError('Missing component or duplicate component ID')
    sums=root/'SHA256SUMS'
    expected={sha+'  '+uid+'-'+v+'.zip' for (uid,v),sha in catalog.items()}
    if sums.is_symlink() or not sums.is_file() or sums.stat().st_size>4194304:
        raise ValueError('Missing or invalid SHA256SUMS')
    lines=sums.read_text(encoding='utf8').splitlines()
    if len(lines)!=len(expected) or set(lines)!=expected:
        raise ValueError('SHA256SUMS differs from catalog')
    if {p.name for p in root.glob('*.zip')}!={uid+'-'+v+'.zip' for uid,v in catalog}:
        raise ValueError('Missing or unexpected archive')
    for prior in previous:
        for key,sha in index(prior).items():
            if key in catalog and catalog[key]!=sha:
                raise ValueError('Changed ZIP without version bump: %s %s'%key)
    for (uid,v),sha in catalog.items():
        path=root/(uid+'-'+v+'.zip')
        if path.is_symlink() or not path.is_file() or digest(path)!=sha:
            raise ValueError('Checksum mismatch: '+path.name)
        with zipfile.ZipFile(path) as z:
            if len(z.namelist())!=len(set(z.namelist())) or z.testzip() is not None:
                raise ValueError('Invalid archive: '+path.name)
            entry='installer/installer.json' if uid=='x4.manager' else uid.split('.')[1]+'.json'
            data=json.loads(z.read(entry))
            if data['version']!=v or data['id']!=('x4.installer' if uid=='x4.manager' else uid):
                raise ValueError('Wrong component identity: '+path.name)
            if uid=='x4.manager':
                registry=json.loads(z.read('core/factory.json'))
                manifests=[name for name in z.namelist() if name.startswith('modules/') and
                           (len(Path(name).parts),Path(name).name) in ((3,'module.json'),(4,'extension.json'))]
                factory={}
                for name in manifests:
                    item=json.loads(z.read(name))
                    key=item['id'],item['version']
                    factory[catalog[key]]=(*key,Path(name).parent.name,Path(name).stem)
    if {sha:(obj['id'],obj['version'],obj['folder'],obj['kind']) for sha,obj in registry.items()}!=factory:
        raise ValueError('Offline package registry differs from catalog')
    return len(catalog)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--previous',type=Path,action='append',default=[])
    args=parser.parse_args()
    try:
        print('OK: %d ZIP'%verify(args.directory,args.previous))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,zipfile.BadZipFile) as error:
        parser.exit(1,'Verification failed: %s\n'%error)
