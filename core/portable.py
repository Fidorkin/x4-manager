"""Filesystem registry. Only trusted, hash-pinned factory assets run in the shell."""
import hashlib
from datetime import date
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

FIXED = ('home', 'settings')
STANDARD = ('development', 'system', 'equipment', 'macros')
IDENT = re.compile(r'(x4|local)\.(module|extension)\.[a-z0-9][a-z0-9._-]{0,95}')
ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError)


def write(path, value):
    with tempfile.NamedTemporaryFile('w', encoding='utf8', dir=str(path.parent), delete=False) as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, str(path))


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError(str(path))
    return json.loads(path.read_text(encoding='utf8'))


def child(base, name):
    p = base / name
    if p.is_symlink() or not p.is_dir():
        raise ValueError(str(p))
    return p


STATE_LAYOUT = 'printer_data\nservices\nstate\n'
STORAGE_LAYOUT = STATE_LAYOUT+'storage\n'
DOWNLOAD_LAYOUT = STORAGE_LAYOUT+'download\n'
STORAGE_NAMES = ('data','logs','temp','trash','backups')
STATE_FILES = {'.server-mode':'installer','.uninstall-client':'uninstaller'}


def installer_root(app):
    marker=app/'.split_runtime'
    if marker.is_symlink():
        raise ValueError('Unsafe runtime marker')
    layout=marker.read_text() if marker.is_file() else None
    if layout not in (None,'','printer_data\n','printer_data\nservices\n',
                      STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT):
        raise ValueError('Unknown runtime layout')
    return (app.parent if layout in ('printer_data\nservices\n',STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT) else app)/'installer'


def release_file(app,name):
    """Use one metadata location, selected by build metadata, never a mixed registry."""
    if name not in ('build_info.json','factory.json'):
        raise ValueError('Unknown release metadata')
    core=child(app,'core')
    installer=installer_root(app)
    legacy=core/'build_info.json'
    new=installer/'build_info.json'
    if new.exists() or new.is_symlink():
        child(installer.parent,'installer')
        if legacy.exists() or legacy.is_symlink():
            raise ValueError('Two build metadata locations')
        primary,other=installer,core
    elif legacy.exists() or legacy.is_symlink():
        primary,other=core,installer
    else:
        raise FileNotFoundError('Missing build metadata')
    result=primary/name
    if name!='build_info.json' and ((other/name).exists() or (other/name).is_symlink()):
        raise ValueError('Factory registry is in the wrong metadata location')
    if result.is_symlink():
        raise ValueError('Unsafe release metadata')
    return result


def user_restore_pending(app):
    journal=app.parent/'.x4-switch.json'
    if journal.is_symlink():
        return True
    if not journal.exists():
        return False
    try:
        return read(journal).get('operation')=='user-restore'
    except ERRORS:
        return True


def require_no_user_restore(app):
    if user_restore_pending(app):
        raise RuntimeError('Pending data restore. Run user_backup.py --recover')


def state_layout(app):
    marker = app/'.split_runtime'
    if marker.is_symlink():
        raise ValueError('Unsafe runtime marker')
    return marker.is_file() and marker.read_text() in (STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT)


def external_storage(app):
    marker=app/'.split_runtime'
    if marker.is_symlink():
        raise ValueError('Unsafe runtime marker')
    return marker.is_file() and marker.read_text() in (STORAGE_LAYOUT,DOWNLOAD_LAYOUT)


def download_layout(app):
    marker=app/'.split_runtime'
    if marker.is_symlink():
        raise ValueError('Unsafe runtime marker')
    return marker.is_file() and marker.read_text()==DOWNLOAD_LAYOUT


def download_dir(app):
    if not download_layout(app):
        return storage(app,'temp')
    folder=child(app.parent,'download')
    if folder.resolve()!=folder or folder.stat().st_dev!=app.stat().st_dev:
        raise ValueError('Unsafe download directory')
    return folder


def storage(app,name):
    if name not in STORAGE_NAMES:
        raise ValueError('Unknown storage folder')
    if not external_storage(app):
        return child(app,name)
    if name=='backups':
        return child(child(app.parent,'backups'),'components')
    return child(app.parent,name)


def state_file(app,name):
    if name not in STATE_FILES:
        raise ValueError('Unknown state file')
    owner=STATE_FILES[name]
    if name=='.server-mode' and state_layout(app) and (app.parent/'updater').is_dir():
        owner='updater'
    parent = child(app.parent,owner) if state_layout(app) else app
    return parent/name


def server_online(app):
    try:
        path = state_file(app,'.server-mode')
        if path.is_symlink():
            return False
        if not path.exists():
            return True
        return path.is_file() and path.stat().st_size<=64 and path.read_text().strip()=='online'
    except (OSError,ValueError):
        return False


def set_online(app,enabled):
    path = state_file(app,'.server-mode')
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('Unsafe server state')
    if enabled:
        if path.exists():
            path.unlink()
    else:
        with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=str(path.parent),delete=False) as out:
            temp = Path(out.name)
            out.write('offline')
            out.flush()
            os.fsync(out.fileno())
        try:
            os.replace(str(temp),str(path))
        finally:
            if temp.exists():
                temp.unlink()


def cards_source(app):
    api = app.parent/'api' if (app/'.split_runtime').is_file() else app/'api'
    current = api/'card_management'
    if current.exists() or current.is_symlink():
        return child(child(api.parent,'api'),'card_management')/'manager_cards.py'
    if (app/'.split_runtime').is_file() or (api/'manager_cards.py').is_file():
        return child(api.parent,'api')/'manager_cards.py'
    return child(app,'core')/'manager_cards.py'


def module_root(app):
    core = child(app, 'core')
    target = core / 'modules'
    if target.exists() or target.is_symlink():
        legacy = app / 'modules'
        if legacy.exists() or legacy.is_symlink():
            raise ValueError('Two module directories: '+str(app))
        return child(core, 'modules')
    return child(app, 'modules')


def fixed_page(app, key):
    if key not in FIXED:
        raise ValueError('Unknown fixed page')
    core = child(app, 'core')
    legacy = core / key.title()
    if legacy.exists() or legacy.is_symlink():
        return child(core, key.title())
    return child(module_root(app), key.title())


def movable_entries(app):
    fixed = {fixed_page(app, key) for key in FIXED}
    return [folder for folder in module_root(app).iterdir() if folder not in fixed]


def pinned_name(name):
    return bool(name) and name[0].isupper()


def local_id(kind):
    return 'local.' + kind + '.' + uuid.uuid4().hex


def init(folder, kind='module', identity=None, version='0.1.0', titles=None):
    if folder.is_symlink():
        raise ValueError('link')
    folder.mkdir(parents=True, exist_ok=True)
    metadata = {'id': identity or local_id(kind), 'version': version}
    if kind == 'extension':
        metadata.update(schema=2, fields=[])
    for language, title in (titles or {'en': folder.name}).items():
        loc = folder / 'languages'
        loc.mkdir(exist_ok=True)
        write(child(folder, 'languages') / (language + '.json'), {'title': title})
    write(folder / 'history.json', [{'version': version, 'date': date.today().isoformat()}])
    write(folder / (kind + '.json'), metadata)


def localized(english,translated):
    """Keep English defaults for individual missing or unusable entries."""
    result=dict(english)
    for key,value in translated.items():
        default=english.get(key)
        if key in english and type(value) is not type(default):
            continue
        if isinstance(value,dict):
            result[key]=localized(default or {},value)
        elif isinstance(value,str) and value.strip():
            result[key]=value
        elif isinstance(value,list) and value:
            result[key]=value
    return result


def language(path, code):
    loc = child(path, 'languages')
    def labels(lang):
        data = read(loc / (lang + '.json'))
        if not isinstance(data, dict) or not all(isinstance(v, (str,dict,list)) for v in data.values()):
            raise ValueError('translations')
        return data
    result = labels('en')
    if code != 'en' and re.fullmatch('[a-z]{2}', code):
        try:
            translated=read(loc/(code+'.json'))
            if isinstance(translated,dict):
                if not isinstance(translated.get('description'),str):
                    translated.pop('description',None)
                result=localized(result,translated)
        except ERRORS:
            pass
    return result


def languages(app):
    return sorted({'ru','en'} | {p.stem for p in child(app/'core','languages').glob('*.json')
                                 if re.fullmatch('[a-z]{2}',p.stem) and not p.is_symlink()})


class ComponentFileError(ValueError):
    def __init__(self,path,reason):
        self.path=path
        self.reason=reason
        super().__init__(reason+' '+str(path))


def report(problems,app,path,reason):
    if problems is not None:
        problems.append(dict(path=str(path.relative_to(app)),reason=reason))


def metadata(path, kind, codes=('ru','en')):
    file=path/(kind+'.json')
    reason='badManifest'
    try:
        item=read(file)
        match=IDENT.fullmatch(item['id'])
        if not match or match[2]!=kind or not re.fullmatch(r'\d+\.\d+\.\d+(-[a-z0-9.-]+)?',item['version']):
            raise ValueError('manifest')
        if kind=='extension':
            for field in ('fields','requires'):
                values=item.get(field,[])
                if not isinstance(values,list) or not all(isinstance(v,str) for v in values):
                    raise ValueError(field)
        file=path/'history.json'
        reason='badHistory'
        item['history']=read(file)
        if not isinstance(item['history'],list) or not all(isinstance(e,dict) and isinstance(e.get('version'),str) for e in item['history']):
            raise ValueError('history')
        reason='badTranslation'
        item['locales']={}
        for code in sorted(set(codes)|{'en'},key=lambda k:k!='en'):
            file=path/'languages'/(code+'.json')
            labels=language(path,code)
            if not isinstance(labels.get('title'),str) or not isinstance(labels.get('description',''),str):
                if code=='en':
                    raise ValueError('Invalid title or description')
                labels=item['locales']['en'].copy()
            item['locales'][code]=labels
            if code in ('ru','en'):
                item[code]=labels['title']
        file=path
        reason='tooLarge'
        if len(json.dumps(item))>65536:
            raise ValueError('Component metadata too large')
        return item
    except ERRORS as error:
        raise ComponentFileError(file,reason) from error


def alias(identity):
    return 'local-' + hashlib.sha256(identity.encode()).hexdigest()[:24]


def module_files(folder):
    # An existing extension named assets still owns its manifest.
    return (folder.name in ('languages','data','scripts') or
            (folder.name=='assets' and not (folder/'extension.json').is_file()))


def scan(app,exclude=None,initialize=True,problems=None,include_inactive=False):
    modules, items, paths, errors, seen = {}, {}, {}, [], {}
    core = child(app, 'core')
    official = read(core / 'identities.json')
    codes = languages(app)
    def claim(identity, folder):
        if identity in seen:
            errors.append('{}: {}, {}'.format(identity, seen[identity].relative_to(app), folder.relative_to(app)))
            return False
        seen[identity] = folder
        return True
    fixed = {key: fixed_page(app, key) for key in FIXED}
    candidates = list(fixed.values()) + sorted(movable_entries(app))
    for folder in candidates:
        try:
            if folder.is_symlink() and not folder.name.startswith('.'):
                report(problems,app,folder,'linkSkipped')
                continue
            if folder==exclude or folder.name.startswith('.') or not folder.is_dir():
                continue
            if folder not in fixed.values() and not any(folder.iterdir()):
                if not initialize:
                    continue
                init(folder)
            module = metadata(folder, 'module',codes)
            key = module['id'].split('.',2)[2] if module['id'].startswith('x4.') else alias(module['id'])
            if module['id']=='x4.module.klipper-config':key='macros'  # Stable workspace/order key.
            if key not in FIXED + STANDARD:
                key = alias(module['id'])
            if (key in FIXED and folder != fixed[key]) or (folder in fixed.values() and fixed.get(key) != folder):
                raise ValueError('fixed page')
            children = sorted(folder.iterdir())
            if (not include_inactive and (module.get('development') is True or (module.get('disabled') and key not in FIXED))) or not claim(module["id"], folder):
                continue
            if key in modules:raise ValueError('duplicate_module_key')
            module['pinned'] = key in FIXED or pinned_name(folder.name)
            modules[key] = module
            paths[module['id']] = folder
        except ERRORS as error:
            report(problems,app,getattr(error,'path',None) or folder,getattr(error,'reason','badFolder'))
            errors.append(str(folder.relative_to(app)))
            continue
        for p in children:
            if p.is_symlink() and not p.name.startswith('.'):
                report(problems,app,p,'linkSkipped')
                continue
            if p==exclude or p.name.startswith('.') or module_files(p) or p.is_symlink() or not p.is_dir():
                continue
            try:
                item = metadata(p, 'extension',codes)
                uid = item['id']
                if not include_inactive and (item.get('development') is True or (item.get('disabled') and uid not in ('x4.extension.printer','x4.extension.update-recovery'))):
                    continue
                code = official.get(uid, alias(uid))
                item.setdefault('fields',[])
                item.update(id=code, permanent_id=uid, module=key, pinned=pinned_name(p.name))
                item.pop('view',None)
                if uid not in official:
                    item.update(schema=2,fields=[],action=None)
                if item.get('schema') == 2:
                    item['description'] = {lang:v.get('description','') for lang,v in item['locales'].items()}
                    view = p / 'view.html'
                    if view.is_symlink() or view.exists():
                        if view.is_symlink() or not view.is_file() or view.stat().st_size > 49152:
                            raise ValueError('view')
                        item['view'] = view.read_text(encoding='utf8')
                if not claim(uid,p):
                    continue
                items[code] = item
                paths[uid] = p
            except ERRORS as error:
                report(problems,app,getattr(error,'path',None) or p/'view.html',getattr(error,'reason','badView'))
                errors.append(str(p.relative_to(app)))
    ready = set(m['id'] for m in modules.values())
    while True:
        before = len(ready)
        ready.update(i['permanent_id'] for i in items.values() if set(i.get('requires',[])) <= ready)
        if len(ready) == before:
            break
    for code, item in list(items.items()):
        if item['permanent_id'] not in ready:
            errors.append(code + ': dependencies')
            del items[code]
    return modules, items, paths, errors


def snapshot(app, hashes, *, problems=None, initialize=True, exclude=None, locations=None):
    modules, items, paths, errors = scan(app,exclude=exclude,initialize=initialize,problems=problems)
    if locations is not None:
        locations.update(paths)
    parts = {}
    for key,item in list(items.items()):
        try:
            parts[key] = {}
            for name,digest in hashes.get(key,{}).items():
                file = paths[item['permanent_id']] / name
                if any(parent.is_symlink() for parent in [file]+list(file.parents)[:len(Path(name).parts)]) or not file.is_file() or file.stat().st_size > 262144:
                    raise ValueError(name)
                raw = file.read_bytes()
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError(name)
                parts[key][name] = raw.decode()
            # Only verified factory standalone renderers may bypass the remote release gate.
            if 'local_only' in item:
                item['local_only'] = bool(item['local_only'] is True and 'init.js' in parts[key])
        except ERRORS:
            report(problems,app,file,'badRenderer')
            errors.append(key)
            del items[key]
    while True:
        valid = {m['id'] for m in modules.values()} | {x['permanent_id'] for x in items.values()}
        broken = [k for k,x in items.items() if not set(x.get('requires',[])) <= valid]
        if not broken:
            break
        for key in broken:
            errors.append(key + ': dependencies')
            del items[key]
    return modules, items, {k:parts[k] for k in items}, errors


def render(asset, hashes):
    """Compatibility entry point for callers of the old renderer."""
    from render_interface import render as render_asset

    return render_asset(asset, hashes)
