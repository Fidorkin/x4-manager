"""Local management for a staged X4 tree. No shell code is executed from archives."""
import argparse
import hashlib
from functools import lru_cache
import io
import ctypes
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time
import uuid
import zipfile
import zlib
from http.client import HTTPConnection

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP / 'core'))
import portable as p

WEEK = 7 * 86400
LIMIT = 32 * 1024 * 1024


def idle():
    conn = HTTPConnection('127.0.0.1',7125,timeout=3)
    try:
        conn.request('GET','/printer/objects/query?print_stats&pause_resume&idle_timeout')
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError('Cannot verify printer status')
        status = json.loads(res.read(65536))['result']['status']
        if (status['print_stats']['state'] not in ('standby','complete','cancelled')
                or status['pause_resume']['is_paused'] is not False
                or status['idle_timeout']['state'] not in ('Idle','Ready')):
            raise RuntimeError('Printer busy')
    finally:
        conn.close()


def space(path, needed):
    if shutil.disk_usage(str(path)).free < needed + 8*1024*1024:
        raise OSError('Not enough free space')


def files(folder, include_dirs=False):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Unsafe directory')
    for root,dirs,names in os.walk(str(folder),onerror=fail):
        for entry in dirs + names:
            path = Path(root) / entry
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError('Unsafe file: '+entry)
            if include_dirs or path.is_file():
                yield path


def fail(err):
    raise err


def directory_state(folder):
    def stamp(path):
        st=path.lstat()
        if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            raise ValueError('Unsafe directory entry')
        return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)

    state={Path('.'):stamp(folder)}
    state.update((path.relative_to(folder),stamp(path)) for path in files(folder,include_dirs=True))
    return state


def require_unchanged(folder,before):
    try:
        if directory_state(folder)==before:
            return
    except (OSError,ValueError):
        pass
    raise SelectionChanged('Extension files changed during preparation')


def archive(folder, target, private=False):
    with zipfile.ZipFile(str(target),'x',zipfile.ZIP_DEFLATED) as out:
        for path in files(folder):
            rel = path.relative_to(folder)
            if private or rel.parts[0] != 'data':
                out.write(str(path),str(rel))


def unpack(path, dest, keep_dirs=False):
    with zipfile.ZipFile(path) as src:
        entries = src.infolist()
        size = sum(f.file_size for f in entries)
        if size > LIMIT or len(entries)>1024:
            raise ValueError('Archive limit')
        space(dest,size)
        for f in entries:
            name = Path(f.filename)
            if (not name.parts or name.is_absolute() or '..' in name.parts or '\\' in f.filename
                    or stat.S_ISLNK(f.external_attr >> 16) or len(name.parts)>12):
                raise ValueError('Invalid ZIP entry')
            if f.is_dir():
                if keep_dirs:
                    (dest/name).mkdir(parents=True,exist_ok=True)
                continue
            dst = dest / name
            dst.parent.mkdir(exist_ok=True,parents=True)
            with dst.open('xb') as stream, src.open(f) as raw:
                shutil.copyfileobj(raw,stream)


def exchange(a,b):
    fn = ctypes.CDLL(None,use_errno=True).renameat2
    if fn(-100,os.fsencode(a),-100,os.fsencode(b),2):
        raise OSError(ctypes.get_errno(),'Atomic exchange failed')


def prefs(folder):
    path = folder / 'data'
    path.mkdir(exist_ok=True)
    return p.child(folder,'data')


def hook(folder,event):
    # Portable lifecycle scripts are declarative and scoped to the extension.
    scripts = folder / 'scripts'
    if not scripts.exists():
        return
    path = p.child(folder,'scripts') / (event+'.json')
    if not path.exists():
        return
    for op in p.read(path):
        if set(op) != {'default','value'} or not re.fullmatch('[a-zA-Z0-9_-]+',op['default']):
            raise ValueError('Unsupported local hook')
        file = prefs(folder) / (op['default']+'.json')
        if not file.exists():
            p.write(file,op['value'])


def folder_for(app, relative):
    name = Path(relative)
    if not name.parts or name.is_absolute() or any(x.startswith('.') for x in name.parts):
        raise ValueError('Path outside components')
    if name.parts[0]=='modules' and len(name.parts) in (2,3):
        kind = 'module' if len(name.parts)==2 else 'extension'
    elif name.parts[:2]==('core','Home') and len(name.parts)==3:
        kind = 'extension'
    else:
        raise ValueError('Invalid component')
    folder = app
    for part in name.parts:
        folder = p.child(folder,part)
    if kind=='extension' and p.module_files(folder):
        raise ValueError('Module-owned directory')
    return folder,kind,p.metadata(folder,kind)


def backup_stamp(path):
    st=path.stat()
    return (st.st_dev,st.st_ino,st.st_mtime_ns,st.st_ctime_ns,st.st_size)


@lru_cache(maxsize=64)
def inspect_extension_backup(path,uid,stamp):
    # Recheck on changes, including replacements with the same file name.
    with zipfile.ZipFile(path) as src:
        entries=src.infolist()
        if len(entries)>1024 or sum(f.file_size for f in entries)>LIMIT:
            return None
        seen=set()
        for item in entries:
            name=Path(item.filename)
            if (not name.parts or name.is_absolute() or '..' in name.parts or
                    len(name.parts)>12 or chr(92) in item.filename or
                    stat.S_ISLNK(item.external_attr>>16) or name in seen):
                return None
            seen.add(name)
        def read_json(name):
            if src.getinfo(name).file_size>1048576:
                raise ValueError('Backup metadata too large')
            return json.loads(src.read(name).decode('utf8'))
        meta=read_json('extension.json')
        if meta['id']!=uid or not re.fullmatch(r'\d+\.\d+\.\d+(-[a-z0-9.-]+)?',meta['version']):
            return None
        history=read_json('history.json')
        if not isinstance(history,list) or not all(isinstance(e,dict) and isinstance(e.get('version'),str) for e in history):
            return None
        labels=read_json('languages/en.json')
        if not isinstance(labels.get('title'),str) or src.testzip() is not None:
            return None
        return meta['version']


def numbered_backups(root):
    paths=[f for f in root.glob('*.zip') if re.fullmatch(r'[0-9]{1,19}[.]zip',f.name)
           and not f.is_symlink() and f.is_file()]
    return sorted(paths,key=lambda f:int(f.stem),reverse=True)


def rotation_plan(root,uid):
    # Reserve one slot for the pending archive, regardless of the printer clock.
    paths=numbered_backups(root)
    if len(paths)<3:
        return []
    ranked=[]
    for path in paths:
        try:
            stamp=backup_stamp(path)
            valid=bool(inspect_extension_backup(path,uid,stamp))
        except OSError:
            # Do not discard an unreadable backup on a transient storage error.
            return []
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError,
                zipfile.BadZipFile,RuntimeError,zlib.error,EOFError):
            valid=False
        ranked.append((valid,path,stamp))
    ranked.sort(key=lambda row:row[0],reverse=True)
    return [(path,stamp) for _,path,stamp in ranked[2:]]


def save_backup(pending,root):
    timestamp=time.time_ns()
    if not 0<=timestamp<10**19:
        raise ValueError('Invalid backup timestamp')
    for offset in range(1024):
        if timestamp+offset>=10**19:
            break
        target=root/(str(timestamp+offset)+'.zip')
        if not target.exists() and not target.is_symlink():
            place(pending,target)
            return
    raise FileExistsError('No free backup name')


def backup_inventory(app,uid):
    root=p.child(app,'backups')/uid
    if root.is_symlink() or not root.is_dir():
        return [],0
    result=[]
    skipped=0
    for path in numbered_backups(root):
        try:
            version=inspect_extension_backup(path,uid,backup_stamp(path))
        except p.ERRORS+(zipfile.BadZipFile,RuntimeError,zlib.error,EOFError):
            version=None
        if not version:
            skipped+=1
            continue
        result.append(dict(file=path.name,version=version,created=int(path.stem)//1000000))
        if len(result)==3:
            break
    return result,skipped


def backup_list(app,uid):
    return backup_inventory(app,uid)[0]


def translations(folder):
    result={}
    for file in p.child(folder,'languages').glob('*.json'):
        if re.fullmatch('[a-z]{2}',file.stem):
            labels=p.read(file)
            if not isinstance(labels,dict):
                raise ValueError('Invalid translation file')
            result[file.stem]=labels
    return result


def translated_labels(previous,current,incoming):
    """Apply local edits per key, keeping lists and changed types atomic."""
    result=dict(incoming)
    for key,value in current.items():
        if key in previous and previous[key]==value:
            continue
        if (isinstance(value,dict) and isinstance(previous.get(key,{}),dict)
                and isinstance(incoming.get(key,{}),dict)):
            group=translated_labels(previous.get(key,{}),value,incoming.get(key,{}))
            if group or key in incoming or key not in previous:
                result[key]=group
        else:
            result[key]=value
    return result


def preserve_languages(target,stage,rollback):
    # Store only the incoming distribution as baseline, before applying user edits.
    baseline=target/'.defaults.json'
    previous=p.read(baseline) if baseline.exists() else {}
    incoming=translations(stage)
    if rollback and (stage/'.defaults.json').exists():
        incoming=p.read(stage/'.defaults.json')
        for file in (stage/'languages').glob('*.json'):
            if re.fullmatch('[a-z]{2}',file.stem):
                file.unlink()
    p.write(stage/'.defaults.json',incoming)
    current=translations(target)
    for code in set(current)|set(incoming):
        if not re.fullmatch('[a-z]{2}',code):
            raise ValueError('Invalid language code')
        labels=translated_labels(previous.get(code,{}),current.get(code,{}),incoming.get(code,{}))
        if labels or code in incoming:
            p.write(stage/'languages'/(code+'.json'),labels)


def install(app,package,destination,update=False,rollback=False,expected=None):
    with tempfile.TemporaryDirectory(dir=str(p.child(app,'temp')),prefix='x4-') as tmp:
        stage = Path(tmp)
        unpack(package,stage)
        obj = p.metadata(stage,'extension')
        uid = obj['id']
        info = p.read(app/'core/build_info.json')
        if obj.get('core') not in (None,info['core_version'],info.get('base_core')):
            raise ValueError('Incompatible core')
        mods,items,paths,issues = p.scan(app)
        available = {m['id'] for m in mods.values()} | {x['permanent_id'] for x in items.values()}
        if not set(obj.get('requires',[])) <= available - {uid}:
            raise ValueError('Missing dependency')
        if (stage/'data').exists():
            shutil.rmtree(str(stage/'data'))
        if not update:
            parent,kind,module = folder_for(app,destination)
            if kind!='module':
                raise ValueError('Choose a module')
            # Local ZIPs never inherit an official identity or trusted privileges.
            manifest = p.read(stage/'extension.json')
            manifest.update(id=p.local_id('extension'),schema=2,fields=[],action=None)
            if manifest.get('disabled'):
                manifest['disabled']=False
            if (stage/'view.html').exists() and (stage/'view.html').stat().st_size>49152:
                raise ValueError('View too large')
            p.write(stage/'extension.json',manifest)
            target = parent / manifest['id'].split('.')[-1]
            prefs(stage)
            hook(stage,'install')
            idle()
            check_id(app,manifest['id'],True)
            check_destination(app,parent,module['id'],target.name)
            place(stage,target)
            return str(target.relative_to(app))
        target,kind,old = folder_for(app,destination)
        if kind!='extension' or old['id']!=uid or paths.get(uid)!=target or issues:
            raise ValueError('Ambiguous update')
        if uid.startswith('x4.'):
            # Core embeds renderer checksums. A new renderer requires a matching core.
            import ast
            runtime=(app/'core/manager_cards.py').read_text(encoding='utf8')
            hashes=next(ast.literal_eval(stmt.value) for stmt in ast.parse(runtime).body
                        if isinstance(stmt,ast.Assign) and isinstance(stmt.targets[0],ast.Name)
                        and stmt.targets[0].id=='BUILTIN_HASHES')
            code=p.read(app/'core/identities.json').get(uid)
            for name,digest in hashes.get(code,{}).items():
                if not (stage/name).is_file() or checksum(stage/name)!=digest:
                    raise ValueError('Different renderer requires a compatible core')
        if uid.startswith('x4.') and not rollback:
            if not expected or checksum(package)!=expected:
                raise ValueError('Verify the official package checksum first')
        if not rollback and not uid.startswith('x4.'):
            raise ValueError('Use a backup for local restore')
        before=directory_state(target)
        idle()
        data=target/'data'
        if data.exists():
            shutil.copytree(str(p.child(target,'data')),str(stage/'data'))
        else:
            prefs(stage)
        preserve_languages(target,stage,rollback)
        hook(stage,'update')
        root=p.child(app,'backups')/uid
        root.mkdir(exist_ok=True)
        root=p.child(app/'backups',uid)
        space(app,sum(f.stat().st_size for f in files(target)))
        with tempfile.TemporaryDirectory(dir=str(root)) as work:
            pending=Path(work)/'copy.zip'
            archive(target,pending,True)
            if not inspect_extension_backup(pending,uid,backup_stamp(pending)):
                raise ValueError('Backup cannot be restored')
            expired=rotation_plan(root,uid)
            idle()
            _,active,paths,issues=p.scan(app,initialize=False)
            if issues or paths.get(uid)!=target or not any(x['permanent_id']==uid for x in active.values()):
                raise SelectionChanged('Updated extension is no longer active')
            require_unchanged(target,before)
            exchange(target,stage)
            try:
                _,active,_,errors=p.scan(app)
                if errors or not any(x['permanent_id']==uid for x in active.values()):
                    raise ValueError('Post-install check failed')
                save_backup(pending,root)
            except Exception:
                exchange(target,stage)
                raise
        for old,stamp in expired:
            try:
                if not old.is_symlink() and backup_stamp(old)==stamp:
                    old.unlink()
            except OSError:
                # The update has committed. Retry cleanup on the next rotation.
                continue


def checksum(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def tidy(app,now):
    for entry in p.child(app,'trash').iterdir():
        if entry.is_symlink() or not re.fullmatch('[a-f0-9]{32}',entry.name):
            continue
        try:
            root,receipt,source,_=trash_entry(app,entry.name)
            if now-receipt['deleted'] >= WEEK:
                shutil.rmtree(str(source))
                (root/'receipt.json').unlink()
                root.rmdir()
        except p.ERRORS:
            continue
    logs = sorted(files(p.child(app,'logs')),key=lambda f:f.stat().st_mtime)
    size = sum(f.stat().st_size for f in logs)
    for f in logs:
        if size <= 10*1024*1024:
            break
        size -= f.stat().st_size
        f.unlink()
    for folder in p.child(app,'temp').glob('x4-*'):
        if folder.is_dir() and not folder.is_symlink() and now-folder.stat().st_mtime>86400:
            shutil.rmtree(str(folder))


def place(source,target):
    # RENAME_NOREPLACE prevents an empty directory created concurrently being lost.
    if target.exists() or target.is_symlink():
        raise FileExistsError(str(target))
    fn=ctypes.CDLL(None,use_errno=True).renameat2
    if fn(-100,os.fsencode(source),-100,os.fsencode(target),1):
        raise OSError(ctypes.get_errno(),'Cannot place component')


def new_module(app,title):
    if (not isinstance(title,str) or title!=title.strip() or
            not re.fullmatch(r'[\w][\w .()-]{0,62}',title) or title.endswith('.')):
        raise ValueError('Enter a single module name')
    root=p.child(app,'modules')
    if any(entry.name.casefold()==title.casefold() for entry in root.iterdir()):
        raise FileExistsError(title)
    with tempfile.TemporaryDirectory(dir=str(p.child(app,'temp')),prefix='x4-') as tmp:
        folder=Path(tmp)/title
        p.init(folder)
        idle()
        place(folder,root/title)
    return str((root/title).relative_to(app))


class SelectionChanged(ValueError):
    pass


def check_selection(folder,kind,uid):
    try:
        manifest=p.read(p.child(folder.parent,folder.name)/(kind+'.json'))
        if manifest['id']==uid and not (kind=='module' and manifest.get('disabled')):
            return
    except p.ERRORS:
        pass
    raise SelectionChanged('Component selection changed')


def check_destination(app,parent,uid,name):
    _,_,paths,_=p.scan(app,initialize=False)
    if paths.get(uid)!=parent:
        raise SelectionChanged('Destination module is no longer active')
    check_selection(parent,'module',uid)
    check_name(parent,name)


def check_name(parent,name):
    if any(x.name.casefold()==name.casefold() for x in parent.iterdir()):
        raise FileExistsError(str(parent/name))


def move(app,relative,destination,selection=None):
    folder,kind,info=folder_for(app,relative)
    parent,target_kind,module=folder_for(app,destination)
    if selection is not None and selection!=(info['id'],module['id']):
        raise SelectionChanged()
    if kind!='extension' or target_kind!='module' or parent==folder.parent:
        raise ValueError('Choose another active module')
    target=parent/folder.name
    idle()
    check_selection(folder,'extension',info['id'])
    check_destination(app,parent,module['id'],folder.name)
    place(folder,target)
    return str(target.relative_to(app))


def component_modules(app):
    yield p.child(p.child(app,'core'),'Home')
    for folder in p.child(app,'modules').iterdir():
        if not folder.name.startswith('.') and not folder.is_symlink() and folder.is_dir():
            yield folder


def extension_manifests(parent):
    for folder in parent.iterdir():
        if (not folder.name.startswith('.') and not folder.is_symlink()
                and folder.is_dir() and not p.module_files(folder)):
            manifest=folder/'extension.json'
            if manifest.is_file():
                yield manifest


def check_id(app,uid,include_trash=False):
    # Disabled components and items awaiting restoration also reserve their IDs.
    manifests=[]
    for folder in component_modules(app):
        manifests.append(folder/'module.json')
        manifests.extend(extension_manifests(folder))
    for deleted in (p.child(app,'trash').iterdir() if include_trash else ()):
        if not deleted.is_symlink() and deleted.is_dir() and not (deleted/'extension').is_symlink():
            manifests.append(deleted/'extension/extension.json')
    for file in manifests:
        try:
            if file.is_file() and p.read(file)['id']==uid:
                raise FileExistsError(uid)
        except FileExistsError:
            raise
        except p.ERRORS:
            continue


def trash_entry(app,token):
    if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{32}',token):
        raise ValueError('Invalid receipt')
    root=p.child(p.child(app,'trash'),token)
    if {x.name for x in root.iterdir()}!={'receipt.json','extension'}:
        raise ValueError('Unexpected trash contents')
    receipt=p.read(root/'receipt.json')
    source=p.child(root,'extension')
    dest=Path(receipt['path'])
    if (len(dest.parts)!=3 or dest.is_absolute() or any(x.startswith('.') for x in dest.parts)
            or not (dest.parts[0]=='modules' or dest.parts[:2]==('core','Home'))
            or dest.name in ('languages','scripts','data')):
        raise ValueError('Invalid receipt path')
    return root,receipt,source,dest.name


def recover(app,token,destination,selection=None):
    root,receipt,source,name=trash_entry(app,token)
    uid=p.metadata(source,'extension')['id']
    check_id(app,uid)
    if destination is None:
        module_id=receipt['module']
        modules,_,paths,_=p.scan(app,initialize=False)
        parent=paths.get(module_id)
        if parent is None or not any(m['id']==module_id for m in modules.values()):
            raise ValueError('Original module unavailable')
    else:
        parent,kind,module=folder_for(app,destination)
        if kind!='module':
            raise ValueError('Choose an active module')
        module_id=module['id']
        if selection is not None and selection[1]!=module_id:
            raise SelectionChanged()
    idle()
    check_id(app,uid)
    check_selection(source,'extension',uid)
    check_destination(app,parent,module_id,name)
    place(source,parent/name)
    # Only remove the receipt and its now empty directory.
    (root/'receipt.json').unlink()
    root.rmdir()


def install_factory(app,destination,archive_path,expected_module=None):
    """Match the exact archive from this distribution before retaining an X4 ID."""
    if archive_path.stat().st_size>LIMIT:
        raise ValueError('Package limit')
    registry=p.read(p.child(app,'core')/'factory.json')
    with archive_path.open('rb') as stream:
        payload=stream.read(LIMIT+1)
    if len(payload)>LIMIT:
        raise ValueError('Package limit')
    entry=registry.get(hashlib.sha256(payload).hexdigest())
    if not entry:
        raise ValueError('Not a factory archive for this kit')
    uid,kind,name=entry['id'],entry['kind'],entry['folder']
    if (kind not in ('module','extension') or not isinstance(name,str)
            or not re.fullmatch(r'[\w-][\w .()-]*',name) or name.endswith(('.', ' '))
            or len(name.encode('utf8'))>255
            or (kind=='extension' and name in ('languages','scripts','data'))):
        raise ValueError('Invalid factory entry')
    base=p.child(app,'modules')
    if kind=='module':
        if (destination!='modules' or expected_module is not None
                or uid in ('x4.module.home','x4.module.settings')):
            raise ValueError('Choose a module ZIP')
        parent=base
    else:
        try:
            parent,dest_kind,module=folder_for(app,destination)
        except p.ERRORS:
            if expected_module is not None:
                raise SelectionChanged('Destination module is unavailable') from None
            raise
        if expected_module is not None and (dest_kind!='module' or module['id']!=expected_module
                                            or module.get('disabled')):
            raise SelectionChanged('Destination module changed')
        if dest_kind!='module' or module.get('disabled'):
            raise ValueError('Choose an active module')
    check_id(app,uid,True)
    check_name(parent,name)
    with tempfile.TemporaryDirectory(dir=str(p.child(app,'temp')),prefix='x4-') as tmp:
        stage=Path(tmp)/name
        stage.mkdir()
        unpack(io.BytesIO(payload),stage)
        meta=p.metadata(stage,kind)
        if (meta['id'],meta['version'])!=(uid,entry['version']):
            raise ValueError('Factory package mismatch')
        if kind=='extension':
            mods,items,_,_=p.scan(app)
            available={m['id'] for m in mods.values()} | {i['permanent_id'] for i in items.values()}
            if not set(meta.get('requires',[]))<=available:
                raise ValueError('Missing dependency')
            prefs(stage)
            hook(stage,'install')
        idle()
        check_id(app,uid,True)
        if kind=='extension':
            check_destination(app,parent,module['id'],name)
        else:
            check_name(p.child(app,'modules'),name)
        place(stage,parent/name)
    return str((parent/name).relative_to(app))


def detach_module(app,relative):
    folder,kind,info=folder_for(app,relative)
    if kind!='module':
        raise ValueError('Choose a module')
    outside=set()
    for parent in component_modules(app):
        if parent==folder:
            continue
        for path in [parent/'module.json',*extension_manifests(parent)]:
            try:
                if path.is_file():
                    outside.add(p.read(path)['id'])
            except p.ERRORS:
                continue
    if info['id'] not in outside:
        raise ValueError('No duplicate module ID')
    idle()
    def state():
        result={}
        for path in [folder]+list(folder.rglob('*')):
            st=path.lstat()
            if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                raise ValueError('Unsafe module entry')
            result[str(path.relative_to(folder))]=(st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        return result
    before=state()
    space(app,sum(v[1] for v in before.values()))
    with tempfile.TemporaryDirectory(dir=str(p.child(app,'temp')),prefix='x4-') as tmp:
        stage=Path(tmp)/folder.name
        shutil.copytree(str(folder),str(stage),symlinks=True)
        for _ in files(stage):
            pass
        remap={info['id']:p.local_id('module')}
        cards={}
        for child in stage.iterdir():
            if not child.is_dir() or child.name.startswith('.') or p.module_files(child):
                continue
            uid=p.metadata(child,'extension')['id']
            if uid in cards:
                raise ValueError('Resolve duplicates within the module first')
            cards[uid]=child/'extension.json'
            if uid in outside:
                remap[uid]=p.local_id('extension')
        manifest=p.read(stage/'module.json')
        manifest['id']=remap[info['id']]
        p.write(stage/'module.json',manifest)
        for uid,path in cards.items():
            raw=p.read(path)
            if uid in remap:
                raw.update(id=remap[uid],schema=2,action=None,fields=[])
            if 'requires' in raw:
                if not isinstance(raw['requires'],list) or not all(isinstance(x,str) for x in raw['requires']):
                    raise ValueError('Invalid dependencies')
                raw['requires']=[remap.get(x,x) for x in raw['requires']]
            p.write(path,raw)
        idle()
        if before!=state():
            raise RuntimeError('Module changed')
        exchange(stage,folder)
    return manifest['id']


def export_data(folder,info,target,internal=False):
    data=p.child(folder,'data')
    entries=list(files(data))
    if not entries and not internal:
        raise ValueError('No data to export')
    size=sum(x.stat().st_size for x in entries)
    if size>LIMIT or len(entries)>1023:
        raise ValueError('Data too large')
    space(target.parent,size)
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as out:
        kind='x4-data-1' if entries else 'x4-empty-backup-1'
        out.writestr('x4-data.json',json.dumps(dict(format=kind,id=info['id'],version=info['version'])))
        if not entries and not any(data.iterdir()):
            out.writestr('data/',b'')
        for file in entries:
            name=file.relative_to(folder)
            if len(name.parts)>12 or chr(92) in str(name):
                raise ValueError('Unsupported data path')
            out.write(file,str(name))
        for sub in data.rglob('*'):
            if sub.is_dir() and not any(sub.iterdir()):
                name=sub.relative_to(folder)
                if len(name.parts)>12 or chr(92) in str(name):
                    raise ValueError('Unsupported data path')
                out.writestr(str(name)+'/',b'')
    with zipfile.ZipFile(target) as src:
        items=src.infolist()
        if (len(items)>1024 or sum(f.file_size for f in items)>LIMIT or
                target.stat().st_size>LIMIT or src.testzip() is not None):
            raise ValueError('Data archive limit')


def previous_data(app,uid):
    root=p.child(app,'backups')/uid
    path=root/'data-before-import.zip'
    if root.is_dir() and not root.is_symlink() and not path.is_symlink() and path.is_file():
        return path
    return None


@lru_cache(maxsize=32)
def inspect_data_backup(path,uid,version,stamp):
    # The stamp invalidates cached CRC checks on writes and atomic replacements.
    if stamp[-1]>LIMIT:
        return 'invalid'
    with zipfile.ZipFile(path) as src:
        entries=src.infolist()
        if len(entries)>1024 or sum(f.file_size for f in entries)>LIMIT:
            return 'invalid'
        seen=set()
        has_files=False
        for item in entries:
            name=Path(item.filename)
            if (not name.parts or name in seen or '..' in name.parts or
                    len(name.parts)>12 or chr(92) in item.filename or
                    stat.S_ISLNK(item.external_attr>>16)):
                return 'invalid'
            seen.add(name)
            if item.filename=='x4-data.json':
                if item.file_size>65536:
                    return 'invalid'
            elif name.parts[0]!='data' or (len(name.parts)==1 and not item.is_dir()):
                return 'invalid'
            elif not item.is_dir():
                has_files=True
        if len(seen)<2 or src.testzip() is not None:
            return 'invalid'
        meta=json.loads(src.read('x4-data.json').decode('utf8'))
        kind='x4-data-1' if has_files else 'x4-empty-backup-1'
        if not isinstance(meta,dict) or not isinstance(meta.get('version'),str):
            return 'invalid'
        if meta!=dict(format=kind,id=uid,version=meta['version']):
            return 'invalid'
        if meta['version']!=version:
            return 'incompatible'
        return 'ready' if has_files else 'empty'


def data_backup_state(app,info):
    try:
        path=previous_data(app,info['id'])
        if path is None:
            return 'none'
        return inspect_data_backup(path,info['id'],info['version'],backup_stamp(path))
    except p.ERRORS+(zipfile.BadZipFile,RuntimeError,zlib.error,EOFError):
        return 'invalid'


def import_data(app,folder,info,source,undo=False):
    if source.stat().st_size>LIMIT:
        raise ValueError('Data archive limit')
    original=directory_state(folder)
    idle()
    with tempfile.TemporaryDirectory(dir=str(p.child(app,'temp')),prefix='x4-') as tmp:
        stage=Path(tmp)
        unpack(source,stage,keep_dirs=True)
        meta=p.read(stage/'x4-data.json')
        # A regular upload must never clear the folder with an empty archive.
        empty=undo and meta.get('format')=='x4-empty-backup-1'
        kind='x4-empty-backup-1' if empty else 'x4-data-1'
        if (meta!=dict(format=kind,id=info['id'],version=info['version']) or
                {x.name for x in stage.iterdir()}!={'x4-data.json','data'}):
            raise ValueError('Incompatible data')
        incoming=p.child(stage,'data')
        if any(files(incoming))==empty:
            raise ValueError('Invalid data content')
        current=p.child(folder,'data')
        before=stage/'previous.zip'
        export_data(folder,info,before,internal=True)
        root=p.child(app,'backups')/info['id']
        root.mkdir(exist_ok=True)
        root=p.child(app/'backups',info['id'])
        idle()
        require_unchanged(folder,original)
        exchange(current,incoming)
        try:
            os.replace(str(before),str(root/'data-before-import.zip'))
        except Exception:
            exchange(current,incoming)
            raise


def action(app,cmd,relative='',arg=None,selection=None):
    if cmd=='detach-module':
        return detach_module(app,relative)
    if cmd=='factory':
        return install_factory(app,relative,Path(arg),expected_module=selection)
    if cmd=='create-module':
        return new_module(app,relative)
    if cmd=='move':
        return move(app,relative,arg,selection)
    if cmd=='tidy':
        return tidy(app,time.time())
    if cmd=='install':
        return install(app,arg,relative)
    if cmd=='restore':
        return recover(app,relative,arg,selection)
    if cmd=='discard':
        root,_,source,_=trash_entry(app,relative)
        idle()
        shutil.rmtree(str(source))
        (root/'receipt.json').unlink()
        root.rmdir()
        return
    folder,kind,info = folder_for(app,relative)
    uid = info['id']
    path = folder/(kind+'.json')
    raw = p.read(path)
    if cmd in ('enable','disable'):
        idle()
        raw['disabled'] = cmd=='disable'
        return p.write(path,raw)
    if kind!='extension':
        raise ValueError('An extension is required')
    if cmd=='data-export':
        return export_data(folder,info,Path(arg))
    if cmd=='data-undo':
        source=previous_data(app,uid)
        if not source or data_backup_state(app,info) not in ('ready','empty'):
            raise ValueError('Missing or incompatible backup')
        return import_data(app,folder,info,source,undo=True)
    if cmd=='data-import':
        return import_data(app,folder,info,Path(arg))
    if cmd=='export':
        return archive(folder,arg)
    if cmd=='rollback':
        root = p.child(p.child(app,'backups'),uid)
        if not any(x['file']==arg for x in backup_list(app,uid)):
            raise ValueError('Invalid backup')
        return install(app,root/arg,relative,True,True)
    idle()
    if cmd=='detach':
        copies=(manifest for parent in component_modules(app)
                for manifest in extension_manifests(parent) if manifest!=path)
        found = False
        for other in copies:
            try:
                if p.read(other)['id']==uid:
                    found=True
                    break
            except p.ERRORS:
                continue
        if not found:
            raise ValueError('No duplicate ID')
        raw.update(id=p.local_id('extension'),schema=2,action=None,fields=[])
        return p.write(path,raw)
    if cmd not in ('trash','purge'):
        raise ValueError(cmd)
    hook(folder,'remove')
    if cmd=='purge':
        return shutil.rmtree(str(folder))
    token = uuid.uuid4().hex
    target = p.child(app,'trash')/token
    target.mkdir()
    p.write(target/'receipt.json',dict(path=relative,deleted=time.time(),module=p.read(folder.parent/'module.json')['id']))
    folder.rename(target/'extension')
    return token


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command',choices='factory create-module move enable disable detach detach-module trash restore discard purge export data-export data-import data-undo install rollback tidy'.split())
    parser.add_argument('path',nargs='?',default='')
    parser.add_argument('arg',nargs='?')
    args = parser.parse_args()
    with (p.child(APP,'temp')/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        print(action(APP,args.command,args.path,args.arg) or 'OK')
