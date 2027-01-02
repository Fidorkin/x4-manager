"""Non-destructive migration to a fresh development tree. Does not start services."""
from pathlib import Path
import shutil
import sys
import ast
import hashlib
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from kit_paths import CORE, UPDATER
sys.path.insert(0,str(CORE))
sys.path.insert(0,str(UPDATER))
import portable as p
from components import files,space
from installer.migration.normalize_names import normalize_legacy_names
from installer.migration.legacy_factory import verified_reference, translated


def copy(source,target):
    if source.is_symlink() or target.exists() or target.is_symlink():
        raise ValueError('Unsafe copy: '+str(source))
    if source.is_dir():
        shutil.copytree(str(source),str(target))
    else:
        shutil.copy2(str(source),str(target))


def hashes(tree):
    text=p.cards_source(tree).read_text(encoding='utf8')
    for stmt in ast.parse(text).body:
        if isinstance(stmt,ast.Assign) and isinstance(stmt.targets[0],ast.Name) and stmt.targets[0].id=='BUILTIN_HASHES':
            return ast.literal_eval(stmt.value)
    raise ValueError('Missing renderer checksums')


def fill_labels(local,defaults):
    added={}
    for key,value in defaults.items():
        if key not in local:
            local[key]=value
            added[key]=value
        elif isinstance(local[key],dict) and isinstance(value,dict):
            nested=fill_labels(local[key],value)
            if nested:
                added[key]=nested
    return added


def overlay(old,added):
    result=dict(old) if isinstance(old,dict) else {}
    for key,value in added.items():
        result[key]=overlay(result.get(key),value) if isinstance(value,dict) else value
    return result


def merge_languages(local,defaults,target,extension=False):
    additions={}
    for file in (defaults/'languages').glob('*.json'):
        existing=local/'languages'/file.name
        out=target/'languages'/file.name
        if not existing.exists():
            if not out.exists():
                copy(file,out)
                if extension:
                    additions[file.stem]=p.read(file)
            continue
        try:
            labels=p.read(existing)
            if not isinstance(labels,dict):
                raise ValueError(str(existing))
        except ValueError:
            # Optional broken translations already fall back to English.
            if local==target and file.name!='en.json':
                continue
            raise
        defaults_for_file=p.read(file)
        added=fill_labels(labels,defaults_for_file)
        if added or local!=target:
            p.write(out,labels)
        if extension and added:
            additions[file.stem]=added
    if additions:
        # Only record strings introduced by this reinstall as factory defaults.
        path=target/'.defaults.json'
        baseline=p.read(path) if path.exists() else {}
        for code,values in additions.items():
            if len(code)==2 and code.isascii() and code.islower() and code.isalpha():
                baseline[code]=overlay(baseline.get(code,{}),values)
        p.write(path,baseline)
    if local!=target:
        for file in (local/'languages').glob('*.json'):
            out=target/'languages'/file.name
            if not out.exists():
                copy(file,out)


def add_resources(source,target):
    if not target.exists():
        copy(source,target)
    elif source.is_dir() and target.is_dir():
        for item in source.iterdir():
            add_resources(item,target/item.name)


def supplement_module(source,target):
    merge_languages(target,source,target)
    for item in source.iterdir():
        if item.name.startswith('.') or item.name in ('module.json','history.json','extension.json','data','scripts','languages'):
            continue
        dest=target/item.name
        if item.is_file() and item.suffix.lower() not in ('.sh','.py','.js'):
            add_resources(item,dest)
        elif item.name=='assets' and item.is_dir() and p.module_files(item) and p.module_files(dest):
            add_resources(item,dest)


def portable(previous,app):
    # Keep the new core pages and UI assets. Carry over user content by permanent ID.
    factory=p.scan(app,include_inactive=True)[2]
    old_assets=hashes(previous)
    new_assets=hashes(app)
    aliases=p.read(app/'core/identities.json')
    with tempfile.TemporaryDirectory(dir=str(app.parent)) as tmp:
        base=Path(tmp)
        modules=p.module_root(app)
        home=p.fixed_page(app,'home')
        settings=p.fixed_page(app,'settings')
        old_home=p.fixed_page(previous,'home')
        old_settings=p.fixed_page(previous,'settings')
        original_modules=p.movable_entries(previous)
        saved=base/modules.relative_to(app)
        saved.parent.mkdir(exist_ok=True,parents=True)
        modules.rename(saved)
        modules.mkdir()
        copy(old_home,home)
        copy(saved/settings.name,settings)
        for folder in original_modules:
            copy(folder,modules/folder.name)
        for name in ('data','trash','backups','logs'):
            if p.external_storage(previous) or (previous/name).is_dir():
                source=p.storage(previous,name)
                # Reject links and special files before copying personal storage.
                list(files(source))
                shutil.rmtree(str(app/name))
                copy(source,app/name)
        for f in ('module.json','history.json'):
            shutil.copyfile(str(saved/home.name/f),str(home/f))
        supplement_module(saved/home.name,home)
        if (old_settings/'data').is_dir():
            copy(old_settings/'data',settings/'data')
        merge_languages(old_settings,settings,settings)
        merge_languages(previous/'core',app/'core',app/'core')
        for parent in [home]+p.movable_entries(app):
            if not parent.is_dir() or parent.name.startswith('.'):
                continue
            module_file=parent/'module.json'
            if parent!=home and module_file.is_file():
                module=p.read(module_file)
                stock=factory.get(module.get('id'))
                if stock and stock.parent==modules:
                    original=base/stock.relative_to(app)
                    if module.get('version')==p.read(original/'module.json')['version']:
                        supplement_module(original,parent)
            for manifest in parent.glob('*/extension.json'):
                folder=manifest.parent
                if folder.name.startswith('.') or p.module_files(folder):
                    continue
                extension=p.read(manifest)
                uid=extension['id']
                if uid not in factory or not uid.startswith(('x4.extension.','local.extension.')):
                    continue
                original=base/factory[uid].relative_to(app)
                if extension.get('version')==p.read(original/'extension.json')['version']:
                    merge_languages(folder,original,folder,extension=True)
                if uid not in aliases:
                    continue
                key=aliases[uid]
                history_file=manifest.parent/'history.json'
                incoming=p.read(original/'history.json')
                previous_history=p.read(history_file)
                if len(incoming)==1 and incoming[0].get('dateKind')=='migration':
                    legacy_entry={k:v for k,v in incoming[0].items() if k not in ('date','dateKind')}
                    if previous_history==[legacy_entry]:
                        p.write(history_file,incoming)
                for name,digest in new_assets.get(key,{}).items():
                    allowed = ('client.js','card.html')
                    if uid == 'x4.extension.emmc':
                        allowed += ('partition/client.js','cleanup/client.js','diagnostics/client.js','css/emmc.css')
                    if uid in ('x4.extension.klipper-config_files','x4.extension.klipper-config_backup'):
                        allowed += ('init.js',)
                    if name not in allowed:
                        raise ValueError('Unknown renderer')
                    target=manifest.parent/name
                    if target.exists():
                        value=hashlib.sha256(target.read_bytes()).hexdigest()
                        if value==digest:
                            continue
                        if value!=old_assets.get(key,{}).get(name):
                            raise ValueError('Review local renderer: '+str(target))
                    source=original/name
                    if hashlib.sha256(source.read_bytes()).hexdigest()!=digest:
                        raise ValueError('Invalid factory renderer')
                    if target.is_symlink() or any(parent.is_symlink() for parent in target.parents if parent != manifest.parent and manifest.parent in parent.parents):
                        raise ValueError('Unsafe renderer: '+str(target))
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(str(source),str(target))
    normalize_legacy_names(previous,app)
    issues=p.snapshot(app,new_assets)[3]
    if issues:
        raise ValueError('Review migration: '+str(issues))


def migrate(previous,app):
    if previous.resolve()==app.resolve() or previous.resolve() in app.resolve().parents:
        raise ValueError('Use a separate destination')
    size = sum(f.stat().st_size for f in files(previous))
    if p.external_storage(previous):
        size += sum(f.stat().st_size for name in ('data','trash','backups','logs') for f in files(p.storage(previous,name)))
    space(app,size)
    if not (previous/'manager-cards.json').is_file():
        raise ValueError('Missing Manager installation')
    if (previous/'core/identities.json').exists():
        portable(previous,app)
    else:
        legacy(previous,app)
    for name in ('.maintenance-password','.server-mode','.uninstall-client'):
        source=p.state_file(previous,name) if name in p.STATE_FILES else previous/name
        target=app/name
        if source.is_symlink() or (source.exists() and not source.is_file()):
            raise ValueError('Review state file: '+name)
        if source.is_file():
            if target.is_file():
                target.unlink()
            copy(source,target)
        elif name=='.server-mode' and target.is_file():
            # Missing mode file means online in the previous runtime, not a fresh default.
            target.unlink()
    errors = p.scan(app)[3]
    if errors:
        raise ValueError('Review migration: '+str(errors))


def legacy(previous,app):
    ids = {v:k for k,v in p.read(app/'core/identities.json').items()}
    _,_,paths,_ = p.scan(app)
    used = set()
    reference_file=app/'installer/migration/legacy_factory.json'
    reference=p.read(reference_file) if reference_file.is_file() else {}
    for module in p.module_root(previous).iterdir():
        if not module.is_dir() or module.name.startswith('.'):
            continue
        target = paths.get('x4.module.'+module.name)
        if not target:
            target = p.module_root(app)/module.name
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
            incoming=p.read(dest/'extension.json')
            upgrade=incoming['version']!=old['version']
            known,disabled=verified_reference(folder,old,incoming,reference) if upgrade else (None,False)
            if dest.parent!=target:
                if (target/dest.name).exists():
                    raise ValueError('Destination occupied')
                dest.rename(target/dest.name)
                dest = target/dest.name
            for lang in p.child(folder,'locales').glob('*.json'):
                out=dest/'languages'/lang.name
                value=p.read(lang)
                if upgrade:
                    value=translated(value,known['locales'].get(lang.name,{}),p.read(out) if out.is_file() else {})
                p.write(out,value)
            if upgrade and disabled:
                p.write(dest/'extension.json',dict(incoming,disabled=True))
            if (folder/'data').exists():
                if (dest/'data').exists():
                    (dest/'data').rmdir()
                copy(folder/'data',dest/'data')
            for custom in folder.iterdir():
                if upgrade and custom.name in known['assets']:
                    # Verified old factory assets are superseded by the new kit.
                    continue
                if custom.name not in ('locales','data','extension.json','.defaults.json'):
                    if (dest/custom.name).is_file():
                        if (dest/custom.name).read_bytes()!=custom.read_bytes():
                            raise ValueError('Review modified files: '+str(custom))
                    else:
                        copy(custom,dest/custom.name)
