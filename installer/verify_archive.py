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
        if (not re.fullmatch(r'(?:x4|local)[.][a-z0-9][a-z0-9._-]*',uid)
                or not re.fullmatch(r'\d+[.]\d+[.]\d+(?:-[a-z0-9.-]+)?',version)
                or not re.fullmatch('[a-f0-9]{64}',sha)
                or row['filename']!=uid+'-'+version+'.zip' or (uid,version) in known):
            raise ValueError('Invalid or duplicate catalog entry')
        known[uid,version]=sha
    return known


def contents(z):
    result={}
    for entry in z.infolist():
        name=entry.filename
        if entry.is_dir():
            continue
        if (name.startswith('/') or chr(92) in name or
                any(part in ('','.','..') for part in name.split('/'))):
            raise ValueError('Unsafe archive path')
        hash_value=hashlib.sha256()
        with z.open(entry) as stream:
            for chunk in iter(lambda:stream.read(131072),b''):
                hash_value.update(chunk)
        result[name]=hash_value.digest()
    return result


def embedded(z,files):
    roots={}
    for name in files:
        path=Path(name)
        parts=path.parts
        if parts[0] in ('installer','uninstaller','updater','printer_detection'):
            if name!=parts[0]+'/'+parts[0]+'.json':
                continue
        elif parts[:2]==('core','modules'):
            if (len(parts),path.name) not in ((4,'module.json'),(5,'extension.json')):
                continue
        elif parts[0]=='modules' or parts[:2] in (('core','Home'),('core','Settings')):
            if (len(parts),path.name) not in ((3,'module.json'),(4,'extension.json')):
                continue
        else:
            continue
        item=json.loads(z.read(name))
        roots[path.parent.as_posix()]=(item['id'],item['version'])
    if len(set(roots.values()))!=len(roots):
        raise ValueError('Duplicate component in manager archive')
    result={key:{} for key in roots.values()}
    for name,value in files.items():
        parent=Path(name).parent
        while parent.parts:
            key=roots.get(parent.as_posix())
            if key:
                result[key][Path(name).relative_to(parent).as_posix()]=value
                break
            parent=parent.parent
        else:
            if name.startswith(('modules/','core/modules/','core/Home/','core/Settings/','installer/','updater/','uninstaller/','printer_detection/')):
                raise ValueError('File without a component: '+name)
    return result


def verify(root,previous=()):
    catalog=index(root/'catalog.json')
    required={'x4.manager','x4.installer','x4.uninstaller','x4.module.home','x4.module.settings'}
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
    standalone={}
    for (uid,v),sha in catalog.items():
        path=root/(uid+'-'+v+'.zip')
        if path.is_symlink() or not path.is_file() or digest(path)!=sha:
            raise ValueError('Checksum mismatch: '+path.name)
        with zipfile.ZipFile(path) as z:
            if len(z.namelist())!=len(set(z.namelist())):
                raise ValueError('Invalid archive: '+path.name)
            hashes=contents(z)
            if uid!='x4.manager':
                standalone[uid,v]=hashes
            entry='installer/installer.json' if uid=='x4.manager' else 'printer_detection.json' if uid=='x4.printer-detection' else uid.split('.')[1]+'.json'
            data=json.loads(z.read(entry))
            if data['version']!=v or data['id']!=('x4.installer' if uid=='x4.manager' else uid):
                raise ValueError('Wrong component identity: '+path.name)
            if uid=='x4.manager':
                if 'core/runtime_files.json' in hashes:
                    expected_runtime=json.loads(z.read('core/runtime_files.json'))
                    actual_runtime={name:value.hex() for name,value in hashes.items()
                                    if name.startswith(('api/','adapter/'))}
                    if expected_runtime!=actual_runtime:
                        raise ValueError('Runtime file list differs from ZIP')
                    for item in json.loads(z.read('adapter/manifest.json'))['adapters']:
                        if actual_runtime.get('adapter/'+item['descriptor'])!=item['sha256']:
                            raise ValueError('Invalid adapter descriptor checksum')
                if 'core/printer_data_files.json' in hashes:
                    expected_data=json.loads(z.read('core/printer_data_files.json'))
                    actual_data={name:value.hex() for name,value in hashes.items()
                                 if name.startswith('printer_data/')}
                    if expected_data!=actual_data or not {'printer_data/printer_data.py','printer_data/printer_stack.py'}<=set(actual_data):
                        raise ValueError('Diagnostic file list differs from ZIP')
                if 'core/service_files.json' in hashes:
                    expected_services=json.loads(z.read('core/service_files.json'))
                    actual_services={name:value.hex() for name,value in hashes.items()
                                     if name.startswith(('installer/','updater/','uninstaller/'))}
                    if expected_services!=actual_services:
                        raise ValueError('Service file list differs from ZIP')
                included=embedded(z,hashes)
                location='installer' if 'installer/build_info.json' in hashes else 'core'
                other='core' if location=='installer' else 'installer'
                if other+'/build_info.json' in hashes or other+'/factory.json' in hashes:
                    raise ValueError('Ambiguous release metadata')
                build=json.loads(z.read(location+'/build_info.json'))
                if build.get('installer_version')!=v:
                    raise ValueError('Build metadata version differs from kit')
                registry=json.loads(z.read(location+'/factory.json'))
                manifests=[name for name in hashes if
                           (name.startswith('modules/') and
                            (len(Path(name).parts),Path(name).name) in ((3,'module.json'),(4,'extension.json')))
                           or (name.startswith('core/modules/') and
                               Path(name).parts[2] not in ('Home','Settings') and
                               (len(Path(name).parts),Path(name).name) in ((4,'module.json'),(5,'extension.json')))]
                factory={}
                for name in manifests:
                    item=json.loads(z.read(name))
                    key=item['id'],item['version']
                    factory[catalog[key]]=(*key,Path(name).parent.name,Path(name).stem)
    if {sha:(obj['id'],obj['version'],obj['folder'],obj['kind']) for sha,obj in registry.items()}!=factory:
        raise ValueError('Offline package registry differs from catalog')
    if set(standalone)!=set(included):
        raise ValueError('Component list differs from manager archive')
    for key,files in standalone.items():
        if files!=included[key]:
            changed=sorted(name for name in set(files)|set(included[key]) if files.get(name)!=included[key].get(name))
            raise ValueError('Component differs from manager archive: '+key[0]+' / '+changed[0])
    return len(catalog)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--previous',type=Path,action='append',default=[])
    args=parser.parse_args()
    try:
        print('OK: %d ZIP'%verify(args.directory,args.previous))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,zipfile.BadZipFile) as error:
        parser.exit(1,'Verification failed: %s\n'%error)


if __name__=='__main__':
    main()
