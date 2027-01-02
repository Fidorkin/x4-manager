"""Build content-addressed component ZIPs from a verified full offline kit."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import tempfile
import zipfile

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from installer.verification import manifest as m
else:
    from installer.verification import manifest as m
from installer.verify_archive import verify, index


def component_for(name, scopes):
    path=PurePosixPath(name)
    for root,uid in scopes:
        if path.parts[:len(root.parts)]==root.parts:
            return uid,path.relative_to(root).as_posix()
    if path.parts[0]=='core' or name=='manager-cards.json':
        return 'x4.core',name
    raise ValueError('unowned_file: '+name)


def packed(folder, uid, version, files):
    with tempfile.NamedTemporaryFile(dir=str(folder),suffix='.zip',delete=False) as tmp:
        path=Path(tmp.name)
    try:
        with zipfile.ZipFile(str(path),'w') as archive:
            for name,data in sorted(files.items()):
                entry=zipfile.ZipInfo(name)
                entry.external_attr=0o100644<<16
                archive.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED)
        raw=path.read_bytes()
        sha=m.digest(raw)
        name=m.artifact_name(uid,version,sha)
        path.rename(folder/name)
        return dict(id=uid,version=version,sha256=sha,size=len(raw),
                    unpacked_size=sum(len(value) for value in files.values()),
                    files={name:m.digest(value) for name,value in sorted(files.items())})
    finally:
        if path.exists():path.unlink()


def build_release(dist, output, previous=None, catalog_release=None):
    """No publication. Output must be a new directory; previous catalog prevents silent version reuse."""
    verify(dist)
    entries=index(dist/'catalog.json')
    release=next(v for uid,v in entries if uid=='x4.manager')
    kit_version=release
    release=catalog_release or release
    if m.version_key(release)<m.version_key(kit_version):raise ValueError('catalog_before_kit')
    prior=m.validate(previous) if previous is not None else {}
    if previous is not None and m.version_key(release)<=m.version_key(previous['release']):
        raise ValueError('new_release_version_required')
    if output.exists() or output.is_symlink():raise FileExistsError(str(output))
    with tempfile.TemporaryDirectory(dir=str(output.parent)) as tmp:
        target=Path(tmp)/'release'; target.mkdir()
        packages=target/'packages'; packages.mkdir()
        with zipfile.ZipFile(str(dist/('x4.manager-'+kit_version+'.zip'))) as full:
            files={name:full.read(name) for name in full.namelist() if not name.endswith('/')}
        # Server mode is a personal state flag; the orchestrator initializes it separately.
        files.pop('.server-mode',None)
        # Ship the factory registry as an immutable seed, not a hash of mutable live state.
        seed=files.pop('manager-cards.json')
        files['core/online_manager_cards_seed.json']=seed
        info=json.loads(files['installer/build_info.json'])
        versions={'x4.core':info['core_version'],'x4.api':info['api_version'],
                  'x4.adapter':kit_version,'x4.printer-data':kit_version}
        roots={k:v for k,v in m.ROOTS.items() if k != 'x4.updater'}
        for path,raw in files.items():
            parts=PurePosixPath(path).parts
            if (parts[0] in ('installer','updater','uninstaller','printer_detection') and len(parts)==2 and parts[1]==parts[0]+'.json'
                    or parts[:2]==('core','modules') and (len(parts),parts[-1]) in ((4,'module.json'),(5,'extension.json'))):
                meta=json.loads(raw); uid=meta['id']
                if uid in versions:raise ValueError('duplicate_component: '+uid)
                roots[uid]=PurePosixPath(path).parent.as_posix()
                versions[uid]=meta['version']
        scopes=sorted(((PurePosixPath(v),k) for k,v in roots.items() if k!='x4.core'),
                      key=lambda pair:len(pair[0].parts),reverse=True)
        grouped={uid:{} for uid in roots}
        for path,raw in files.items():
            uid,name=component_for(path,scopes)
            grouped[uid][name]=raw
        catalog=[]
        for uid, values in sorted(grouped.items()):
            old=prior.get(uid)
            checksums={name:m.digest(value) for name,value in values.items()}
            version=versions[uid]
            # Runtime adapters/data currently have no independent SemVer metadata;
            # carry their previous version forward when their bytes are unchanged.
            if uid in ('x4.adapter','x4.printer-data') and old and old['files']==checksums:
                version=old['version']
            if old and (m.version_key(version)<m.version_key(old['version']) or
                        version==old['version'] and old['files']!=checksums):
                raise ValueError('component_version_not_bumped: '+uid)
            row=packed(packages,uid,version,values)
            row['root']=roots[uid]
            row['requires']={}
            catalog.append(row)
        rows={r['id']:r for r in catalog}
        for row in catalog:
            uid=row['id']
            # Exact compatible signed-off release set. Dependencies form an acyclic graph.
            if uid!='x4.core' and uid!='x4.installer':
                row['requires']['x4.core']=rows['x4.core']['version']
            if uid in ('x4.installer','x4.module.klipper-config') and 'x4.module.klipper-config' in rows:
                # Older selective updaters cannot migrate the permanent module ID.
                row['requires']['x4.uninstaller']=rows['x4.uninstaller']['version']
            if uid=='x4.printer-detection':
                row['requires']['x4.api']=rows['x4.api']['version']
            if uid.startswith('x4.extension.'):
                parent=next(r for r in catalog if r['id'].startswith('x4.module.') and
                            r['root']==row['root'].rsplit('/',1)[0])
                row['requires'][parent['id']]=parent['version']
                # Renderer trust is pinned by the API in this generation. Explicitly
                # plan its matching package rather than letting an update fail at activation.
                if any(name in row['files'] for name in ('card.html','init.js','client.js')):
                    row['requires']['x4.api']=rows['x4.api']['version']
        result=dict(schema=m.SCHEMA,release=release,components=catalog)
        m.validate(result)
        (target/'current.json').write_text(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
        target.rename(output)
    return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('dist',type=Path);p.add_argument('output',type=Path);p.add_argument('--previous',type=Path)
    p.add_argument('--catalog-release')
    a=p.parse_args()
    print(len(build_release(a.dist,a.output,m.parse(a.previous.read_bytes()) if a.previous else None,a.catalog_release)['components']))
