"""Filesystem registry. Only trusted, hash-pinned factory assets run in the shell."""
import hashlib
import html
from datetime import date
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

FIXED = ('home', 'settings')
STANDARD = ('development', 'system', 'equipment')
IDENT = re.compile(r'(x4|local)\.(module|extension)\.[a-z0-9][a-z0-9.-]{0,95}')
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


def scan(app,exclude=None,initialize=True,problems=None):
    modules, items, paths, errors, seen = {}, {}, {}, [], {}
    core = child(app, 'core')
    base = child(app, 'modules')
    official = read(core / 'identities.json')
    codes = languages(app)
    def claim(identity, folder):
        if identity in seen:
            errors.append('{}: {}, {}'.format(identity, seen[identity].relative_to(app), folder.relative_to(app)))
            return False
        seen[identity] = folder
        return True
    candidates = [child(core, 'Home'), child(core, 'Settings')] + sorted(base.iterdir())
    for folder in candidates:
        try:
            if folder.is_symlink() and not folder.name.startswith('.'):
                report(problems,app,folder,'linkSkipped')
                continue
            if folder==exclude or folder.name.startswith('.') or not folder.is_dir():
                continue
            if folder.parent == base and not any(folder.iterdir()):
                if not initialize:
                    continue
                init(folder)
            module = metadata(folder, 'module',codes)
            key = module['id'].split('.',2)[2] if module['id'].startswith('x4.') else alias(module['id'])
            if key not in FIXED + STANDARD:
                key = alias(module['id'])
            if (key in FIXED and folder != core / key.title()) or (folder.parent == core and key != folder.name.lower()):
                raise ValueError('fixed page')
            children = sorted(folder.iterdir())
            if module.get('disabled') or not claim(module["id"], folder):
                continue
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
                if item.get('disabled'):
                    continue
                code = official.get(uid, alias(uid))
                item.setdefault('fields',[])
                item.update(id=code, permanent_id=uid, module=key)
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
                if file.is_symlink() or not file.is_file() or file.stat().st_size > 262144:
                    raise ValueError(name)
                raw = file.read_bytes()
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError(name)
                parts[key][name] = raw.decode()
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
    if asset.name not in ('index.html','app.js'):
        return asset.read_bytes()
    app = asset.parents[2]
    mods, items, parts, errors = snapshot(app, hashes)
    source = asset.read_text(encoding='utf8')
    pages = [k for k in STANDARD if k in mods] + [k for k in mods if k not in STANDARD + FIXED]
    if asset.name == 'index.html':
        extra = ''.join('<button type="button" data-language="'+lang+'">'+lang.upper()+'</button>' for lang in languages(app) if lang not in ('ru','en'))
        source = source.replace('data-language="en">EN</button>','data-language="en">EN</button>'+extra)
        links = dict(re.findall(r'(<div class="nav-module" data-module="([a-z]+)".*?</div>)',source))
        templates = {k:v for v,k in links.items()}
        nav = []
        sections = []
        for key in pages:
            link = templates.get(key, templates['development'].replace('development',key))
            nav.append(re.sub(r'(<span class="nav-label"[^>]*>).*?</span>',lambda m:m[1]+html.escape(mods[key]['en'])+'</span>',link))
            sections.append('<section class="page" data-view="{0}"><div class="card-grid"><!--module:{0}--></div></section>'.format(key))
        a = source.index('<div class="nav-module"')
        b = source.index('<a class="nav-item" href="#settings"')
        source = source[:a] + '\n'.join(nav) + source[b:]
        a = source.index('<section class="page" data-view="system"')
        b = source.index('<section class="page" data-view="settings"')
        source = source[:a] + '\n'.join(sections) + source[b:]
        for key in pages + ['home']:
            cards = []
            for code,item in items.items():
                if item['module'] == key:
                    cards.append(parts[code].get('card.html') or ('<article class="card" data-order-id="'+code+'"><div class="card-header"><h2></h2></div><div class="card-body"></div></article>'))
            source = source.replace('<!--module:'+key+'-->', '\n'.join(cards))
    else:
        views = json.dumps(['home']+pages)
        source = source.replace('["home", "development", "system", "equipment"]',views).replace('["home", "system", "equipment", "development"]',views)
        source = re.sub(r'var moduleVersions = \{[^}]*\}',lambda _: 'var moduleVersions = '+json.dumps({k:m['version'] for k,m in mods.items()}),source)
        source = re.sub(r'/\*extension:([a-z0-9-]+)\*/',lambda m:parts.get(m[1],{}).get('client.js',''),source)
        source = source.replace('/*extension-locales*/',json.dumps({k:v['locales'] for k,v in items.items()}))
        favorites={lang:mods['settings']['locales'][lang] for lang in languages(app)} if 'settings' in mods else {}
        source=source.replace('/*favorite-labels*/null',json.dumps(favorites)).replace('/*dependency-labels*/null',json.dumps(favorites))
        messages = {}
        for lang in languages(app):
            labels = language(app / 'core',lang)
            labels.update({key:m['locales'][lang]['title'] for key,m in mods.items()})
            if 'orderHelp' in favorites.get(lang,{}):
                labels['orderHelp']=favorites[lang]['orderHelp']
            messages[lang] = labels
        source = source.replace('/*core-labels*/',json.dumps(messages))
        history = {k:dict(version=v['version'],history=v['history'])
                   for group in (mods,items) for k,v in group.items()}
        keys=('versionHistory','currentVersion','closeVersionDialog','migrationDate','noVersionDate')
        labels={lang:{key:values.get(key) or messages['en'].get(key,key) for key in keys}
                for lang,values in messages.items()}
        source = source.replace('/*history-labels*/',json.dumps(labels))
        source = source.replace('/*component-history*/',json.dumps(history))
    return source.encode()
