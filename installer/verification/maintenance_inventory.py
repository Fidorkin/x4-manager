"""Read-only maintenance inventory; disabled components are not hashed."""
from pathlib import Path
from installer.verification import manifest as m
from installer.verification.local_inventory import Inventory, read_json, safe_path

PROTECTED={'x4.module.home','x4.module.settings','x4.extension.update-recovery','x4.extension.printer'}
NAMES={'x4.module.klipper-config':('klipper_config','klipper_config'),'x4.core':('Ядро','Core'),'x4.api':('API','API'),'x4.adapter':('Адаптеры','Adapters'),
       'x4.printer-data':('Данные принтеров','Printer data'),
       'x4.printer-detection':('Определение принтера','Printer detection'),'x4.installer':('Установщик','Installer'),
       'x4.uninstaller':('Удаление Manager','Uninstaller'),'x4.updater':('Обновление','Updater')}
RECEIPT='.maintenance-installed.json'


def installed(root):
    """The receipt contains validated full release manifests, never executable code."""
    try:
        value=read_json(safe_path(root,'app/'+RECEIPT))
        if set(value)!={'catalogs','sources'}:raise ValueError('invalid_receipt')
        catalogs={c['release']:m.validate(c) for c in value['catalogs']}
        rows={uid:catalogs[release][uid] for uid,release in value['sources'].items()}
        return value,rows
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None,{}


def receipt(catalog,previous=None,selected=None):
    if previous is None:
        return {'catalogs':[catalog],'sources':{r['id']:catalog['release'] for r in catalog['components']}}
    catalogs={c['release']:c for c in previous['catalogs']}
    catalogs[catalog['release']]=catalog
    sources=dict(previous['sources'])
    for uid in selected:sources[uid]=catalog['release']
    return {'catalogs':[catalogs[v] for v in sorted(set(sources.values()))],'sources':sources}


def metadata(folder,kind):
    try:return read_json(safe_path(folder,kind+'.json'))
    except (OSError,ValueError,TypeError):return {}


def label(folder,locale,fallback):
    try:
        value=read_json(safe_path(folder,'languages/'+locale+'.json')).get('title')
        return value if isinstance(value,str) and value else fallback
    except (OSError,ValueError,TypeError,AttributeError):return fallback


def report(root,catalog=None,verify=False,online=False):
    inventory=Inventory(root);installed_receipt, old=installed(root)
    target=m.validate(catalog) if catalog else {}
    ids=set(target)|set(old)|set(inventory.versions)
    # The catalog has no mutable paths; local parent ownership takes precedence after moves.
    roots={r['root']:uid for uid,r in {**old,**target}.items() if uid.startswith('x4.module.')}
    parents={path:uid for uid,path in inventory.paths.items() if uid.startswith('x4.module.')}
    result=[]
    for uid in sorted(ids):
        incoming=target.get(uid); prior=old.get(uid)
        row=incoming or prior
        kind=uid.split('.')[1] if uid.startswith(('x4.module.','x4.extension.')) else 'component'
        folder=inventory.folder(row) if row else inventory.paths.get(uid)
        local=inventory.versions.get(uid)
        if local is None and prior and kind=='component' and folder and folder.is_dir():local=prior['version']
        if local is None and incoming and kind=='component' and verify and inventory.matches(incoming):local=incoming['version']
        meta=metadata(folder,kind) if folder and folder.is_dir() and kind!='component' else {}
        protected=kind=='component' or uid in PROTECTED
        # A draft is a declaration, not a version suffix. A withdrawn managed package
        # is also unavailable, even when its old metadata says disabled.
        development=(kind!='component' and not protected and
                     (meta.get('development') is True or (catalog is not None and not incoming and uid.startswith('x4.') and
                      (prior is None or m.version_key(catalog['release'])>=m.version_key(installed_receipt['sources'][uid])))))
        disabled=not protected and meta.get('disabled') is True
        parent=None
        if kind=='extension':
            parent=parents.get(folder.parent) if folder else None
            if parent is None and row:parent=roots.get(row['root'].rsplit('/',1)[0])
            parent_folder=inventory.paths.get(parent)
            if parent_folder and parent not in PROTECTED and metadata(parent_folder,'module').get('disabled') is True:
                disabled=True
        ru,en=NAMES.get(uid,(uid,uid))
        path=folder.relative_to(inventory.app).as_posix() if folder and kind!='component' and inventory.app in folder.parents else None
        history=[]
        if folder and folder.is_dir():
            if kind!='component':ru,en=label(folder,'ru',ru),label(folder,'en',en)
            try:
                history=read_json(safe_path(folder,'history.json'))
                if not isinstance(history,list):history=[]
            except (OSError,ValueError,TypeError):pass
        integrity=None
        version=incoming['version'] if online and incoming else None
        # Compare installed version with its own expected files, not a future version.
        expected=prior if prior and prior['version']==local else incoming if incoming and incoming['version']==local else None
        if development:state='withdrawn' if meta.get('retired') is True else 'development';version=None
        elif disabled:state='disabled';version=None
        elif local is None and kind!='component' and (not folder or not folder.is_dir()):state='missing'
        elif verify and expected and not inventory.matches(expected):state='repair';integrity=False
        elif local is None and incoming and verify:state='repair';integrity=False
        elif verify and expected:
            integrity=True
            state='update' if version and m.version_key(version)>m.version_key(local) else 'newer' if version and m.version_key(local)>m.version_key(version) else 'current' if online else 'unchecked'
        elif version and local and m.version_key(version)>m.version_key(local):state='update'
        elif online and not incoming:state='development' if uid.startswith('x4.') else 'local'
        else:state='unchecked'
        result.append(dict(id=uid,kind=kind,parent=parent,name={'ru':ru,'en':en},history=history,path=path,
                           installed=local,available=version,state=state,integrity=integrity,protected=protected,
                           enabled=not disabled and not development,development=development,own_disabled=meta.get('disabled') is True,requires=incoming['requires'] if incoming else {}))
    return result
