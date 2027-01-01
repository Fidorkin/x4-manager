"""Generate reproducible development archives locally. Never publish from this script."""
from pathlib import Path
import hashlib
import json
import os
import sys
import tempfile
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build import build, VERSION, ROOT, registry as p
sys.path.insert(0,str(ROOT/'installer/update'))
from components import files
from verify_archive import verify


def pack(folder,dest,identity,version):
    name = identity+'-'+version+'.zip'
    path = dest/name
    with zipfile.ZipFile(str(path),'x') as out:
        if identity=='x4.manager':
            for directory in ('temp','logs','backups','data','trash'):
                out.writestr(zipfile.ZipInfo(directory+'/'),b'')
            for manifest in sorted(folder.rglob('extension.json')):
                out.writestr(zipfile.ZipInfo(manifest.parent.relative_to(folder).as_posix()+'/data/'),b'')
        for file in sorted(files(folder)):
            rel=file.relative_to(folder)
            if set(rel.parts) & {'__pycache__','data','trash','backups','temp','logs'}:
                continue
            entry = zipfile.ZipInfo(rel.as_posix())
            entry.external_attr = 0o100644 << 16
            out.writestr(entry,file.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    return dict(id=identity,version=version,filename=name,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),status='development')


def package(dest,include_online_engine=True):
    if dest.exists():
        raise FileExistsError(str(dest))
    with tempfile.TemporaryDirectory(dir=str(dest.parent)) as work:
        stage = Path(work)/'dist'
        stage.mkdir()
        app = Path(work)/'app'
        build(app,include_online_engine=include_online_engine)
        rows=[]
        factory={}
        mods,items,paths,issues=p.scan(app,include_inactive=True)
        if issues:
            raise ValueError(issues)
        for obj in items.values():
            identity=obj['permanent_id']
            rows.append(pack(paths[identity],stage,identity,obj['version']))
            if paths[identity].parent in p.movable_entries(app):
                factory[rows[-1]['sha256']]=dict(id=identity,kind='extension',folder=paths[identity].name,version=obj['version'])
        for module in mods.values():
            identity=module['id']
            shell=Path(work)/identity
            shell.mkdir()
            for f in files(paths[identity]):
                rel=f.relative_to(paths[identity])
                # Keep module-owned files, excluding independent extension subtrees.
                if len(rel.parts)==1 or not (paths[identity]/rel.parts[0]/'extension.json').is_file():
                    (shell/rel).parent.mkdir(exist_ok=True,parents=True)
                    (shell/rel).write_bytes(f.read_bytes())
            rows.append(pack(shell,stage,identity,module['version']))
            if paths[identity] in p.movable_entries(app):
                factory[rows[-1]['sha256']]=dict(id=identity,kind='module',folder=paths[identity].name,version=module['version'])
        p.write(p.release_file(app,'factory.json'),factory)
        from installer.build_tools.layout_runtime import write_service_manifest
        write_service_manifest(app)
        service_rows=[]
        for kind in ('installer','uninstaller','printer_detection'):
            metadata=p.read(app/kind/(kind+'.json'))
            service_rows.append(pack(app/kind,stage,metadata['id'],metadata['version']))
        rows=service_rows+rows
        rows.insert(0,pack(app,stage,'x4.manager',VERSION))
        p.write(stage/'catalog.json',rows)
        (stage/'SHA256SUMS').write_text(''.join(i['sha256']+'  '+i['filename']+'\n' for i in rows))
        verify(stage)
        stage.rename(dest)


if __name__=='__main__':
    package(Path(sys.argv[1]).absolute())
