"""Non-destructive migration to a fresh development tree. Does not start services."""
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'core'))
sys.path.insert(0,str(ROOT/'updater'))
import portable as p
from components import files,space


def copy(source,target):
    if source.is_symlink() or target.exists() or target.is_symlink():
        raise ValueError('Unsafe copy: '+str(source))
    if source.is_dir():
        shutil.copytree(str(source),str(target))
    else:
        shutil.copy2(str(source),str(target))


def migrate(previous,app):
    if previous.resolve()==app.resolve() or previous.resolve() in app.resolve().parents:
        raise ValueError('Use a separate destination')
    size = sum(f.stat().st_size for f in files(previous))
    space(app,size)
    if not (previous/'manager-cards.json').is_file():
        raise ValueError('Missing Manager installation')
    if (previous/'core/identities.json').exists():
        # A core recovery keeps the entire existing component set and user state.
        for name in ('modules','core/Home','core/Settings','data','trash','backups','logs'):
            if (previous/name).is_dir():
                shutil.rmtree(str(app/name))
                copy(previous/name,app/name)
    else:
        legacy(previous,app)
    for name in ('.maintenance-password','.server-mode','.uninstall-client'):
        if (previous/name).is_file():
            if (app/name).is_file():
                (app/name).unlink()
            copy(previous/name,app/name)
    errors = p.scan(app)[3]
    if errors:
        raise ValueError('Review migration: '+str(errors))


def legacy(previous,app):
    ids = {v:k for k,v in p.read(app/'core/identities.json').items()}
    _,_,paths,_ = p.scan(app)
    used = set()
    for module in p.child(previous,'modules').iterdir():
        if not module.is_dir() or module.name.startswith('.'):
            continue
        target = paths.get('x4.module.'+module.name)
        if not target:
            target = app/'modules'/module.name
            if target.exists():
                raise ValueError('Duplicate module: '+module.name)
            p.init(target)
        for folder in module.iterdir():
            if not folder.is_dir() or folder.name.startswith('.'):
                continue
            old = p.read(folder/'extension.json')
            key = old['id']
            if key in used:
                raise ValueError('Duplicate legacy key: '+key)
            used.add(key)
            if key not in ids:
                dest = target / folder.name
                copy(folder,dest)
                if (dest/'locales').is_dir():
                    (dest/'locales').rename(dest/'languages')
                old.update(id=p.local_id('extension'),schema=2,fields=[],action=None)
                p.write(dest/'extension.json',old)
                p.write(dest/'history.json',[{'version':old['version']}])
                continue
            dest = paths[ids[key]]
            if p.read(dest/'extension.json')['version']!=old['version']:
                raise ValueError('Legacy release differs from the kit: '+key)
            if dest.parent!=target:
                if (target/dest.name).exists():
                    raise ValueError('Destination occupied')
                dest.rename(target/dest.name)
                dest = target/dest.name
            for lang in p.child(folder,'locales').glob('*.json'):
                p.write(dest/'languages'/lang.name,p.read(lang))
            if (folder/'data').exists():
                (dest/'data').rmdir()
                copy(folder/'data',dest/'data')
            for custom in folder.iterdir():
                if custom.name not in ('locales','data','extension.json','.defaults.json'):
                    if (dest/custom.name).is_file():
                        if (dest/custom.name).read_bytes()!=custom.read_bytes():
                            raise ValueError('Review modified files: '+str(custom))
                    else:
                        copy(custom,dest/custom.name)
