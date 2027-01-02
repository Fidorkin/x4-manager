"""Merge personal content into a verified factory candidate by permanent ID.

Only data and translations/disabled state are carried into managed components.
Withdrawn and local components retain their files; the former remain disabled.
The entire previous app is also retained in the transaction's rollback slot.
"""
import json
from pathlib import Path
import re

from installer.verification import manifest as m
from installer.recovery.fs_ops import copy_file,copy_tree,identity
from installer.verification.local_inventory import read_json,safe_path
from installer.migration.overrides import Overrides, valid_json

LOCAL=re.compile(r'local\.(module|extension)\.[a-z0-9][a-z0-9._-]{0,80}')
FIXED={'x4.module.home':'Home','x4.module.settings':'Settings'}
RESOURCES={'languages','data','scripts','assets'}


def old_components(app,rows):
    mods=safe_path(app,'core/modules')
    result={}
    canonical={row['root']:uid for uid,row in rows.items() if uid.startswith(('x4.module.','x4.extension.'))}
    def record(folder,kind,parent=None):
        path=safe_path(app,folder.relative_to(app)/(kind+'.json'))
        info=None
        try:
            item=read_json(path);uid=item['id'];m.version_key(item['version'])
            if not isinstance(uid,str) or not (m.ID.fullmatch(uid) or LOCAL.fullmatch(uid)) or uid.split('.')[1]!=kind:
                raise ValueError('invalid_component_identity')
            info=item
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            uid=canonical.get(folder.relative_to(app).as_posix())
            if uid is None:raise ValueError('unrecognized_local_component: '+str(folder))
        if uid in result:raise ValueError('duplicate_local_component: '+uid)
        if kind=='module' and (uid in FIXED and folder.name!=FIXED[uid] or folder.name in FIXED.values() and uid not in FIXED):
            raise ValueError('invalid_fixed_page')
        result[uid]={'path':folder,'parent':parent,'info':info}
        return uid
    if not mods.exists():return result
    if identity(mods) is None:raise ValueError('invalid_module_root')
    for folder in sorted(mods.iterdir()):
        if folder.name.startswith('.'):continue
        if folder.is_symlink():raise ValueError('symlink_in_module_root')
        if not folder.is_dir():continue
        if not any(folder.iterdir()) and folder.relative_to(app).as_posix() not in canonical:continue
        module=record(folder,'module')
        for ext in sorted(folder.iterdir()):
            if ext.name.startswith('.'):continue
            if ext.is_symlink():raise ValueError('symlink_in_module')
            if not ext.is_dir() or ext.name in ('languages','data','scripts') or ext.name=='assets' and not (ext/'extension.json').exists():continue
            record(ext,'extension',module)
    return result


def merged_labels(new,old,baseline):
    """Three-way merge when known defaults exist; otherwise retain old labels.

    New keys are always present. Removed factory keys disappear; personal keys remain.
    """
    result=dict(new)
    for key,value in old.items():
        if key in baseline and baseline[key]==value:continue
        if isinstance(value,dict) and isinstance(new.get(key),dict):
            result[key]=merged_labels(new[key],value,baseline.get(key,{}) if isinstance(baseline.get(key),dict) else {})
        else:result[key]=value
    return result


def preserve_languages(uid,source,target,overrides,guard,previous,prior_uid=None):
    local=source/'languages';dest=target/'languages'
    if local.is_symlink():raise ValueError('unsafe_language_directory')
    if not local.is_dir():return
    dest.mkdir(exist_ok=True)
    try:defaults=read_json(safe_path(source,'.defaults.json'))
    except (OSError,ValueError,TypeError):defaults={}
    if not isinstance(defaults,dict):defaults={}
    for file in sorted(local.glob('*.json')):
        guard()
        if not re.fullmatch(r'[a-z]{2}\.json',file.name):continue
        # A corrupt optional translation is repaired from factory; original survives in the rollback copy.
        try:old=read_json(safe_path(local,file.name))
        except (OSError,ValueError,TypeError):continue
        if not isinstance(old,dict):continue
        out=dest/file.name
        if not out.exists():copy_file(file,out,guard);continue
        new=valid_json(out.read_bytes());name=('core/' if uid=='x4.core' else '')+'languages/'+file.name
        base=defaults.get(file.stem,{})
        try:
            prior=safe_path(previous,'.online-factory/'+(prior_uid or uid)+'/'+name)
            if prior.is_file():base=valid_json(prior.read_bytes())
        except (OSError,ValueError,TypeError):pass
        if not isinstance(base,dict):base={}
        if prior_uid=='x4.module.macros' and uid=='x4.module.klipper-config' and file.stem in ('ru','en'):
            base=dict(base)
            base.setdefault('title',{'ru':'Макросы','en':'Macros'}[file.stem])
        combined=merged_labels(new,old,base)
        # Avoid changing the encoding or hashes of unchanged files.
        if combined!=new:overrides.write(uid,name,out,(json.dumps(combined,ensure_ascii=False,indent=2)+'\n').encode())


def personal(uid,old,target,overrides,guard,previous):
    if old is None:return
    source=old['path'];data=safe_path(source,'data')
    if data.is_dir():copy_tree(data,target/'data',guard)
    preserve_languages(uid,source,target,overrides,guard,previous,old.get("previous_id"))
    info=old['info'] or {}
    if info.get('disabled') is True and uid not in FIXED and uid not in ('x4.extension.printer','x4.extension.update-recovery'):
        name=uid.split('.')[1]+'.json';out=target/name
        value=valid_json(out.read_bytes())
        if value.get('disabled') is not True:
            value['disabled']=True;overrides.write(uid,name,out,(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode())


def merge(previous,candidate,catalog,guard):
    rows=m.validate(catalog);old=old_components(previous,rows)
    # The card keeps its UI/order ID and any locally moved folder or data.
    previous_id='x4.extension.macros-klipper-config'
    renamed_id='x4.extension.klipper-config_files'
    if renamed_id in rows and previous_id in old and previous_id not in rows:
        if renamed_id in old:
            raise ValueError('duplicate_local_component: '+renamed_id)
        old[renamed_id]=old.pop(previous_id)
    previous_module='x4.module.macros'
    renamed_module='x4.module.klipper-config'
    if renamed_module in rows and previous_module in old and previous_module not in rows:
        if renamed_module in old:raise ValueError('duplicate_local_component: '+renamed_module)
        old[renamed_module]=old.pop(previous_module)
        old[renamed_module]['previous_id']=previous_module
        for record in old.values():
            if record['parent']==previous_module:record['parent']=renamed_module
    stock={uid:row for uid,row in rows.items() if uid.startswith(('x4.module.','x4.extension.'))}
    mods=candidate/'core/modules';factory=candidate/'core/.factory-modules';mods.rename(factory);mods.mkdir()
    overrides=Overrides(candidate)
    destinations={};source_parents={row['root']:uid for uid,row in stock.items() if uid.startswith('x4.module.')}
    for uid in sorted(set(old)|set(stock)):
        if uid.split('.')[1]!='module':continue
        guard();prior=old.get(uid);row=stock.get(uid)
        folder=FIXED.get(uid) or (prior['path'].name if prior else Path(row['root']).name)
        if prior and prior.get('previous_id')==previous_module and folder=='macros':
            folder=Path(row['root']).name
        dest=mods/folder
        if dest.exists():raise ValueError('module_destination_collision: '+folder)
        dest.mkdir();destinations[uid]=dest
        if row:
            original=factory/Path(row['root']).name
            for name in row['files']:copy_file(original/name,dest/name,guard)
            personal(uid,prior,dest,overrides,guard,previous)
        else:
            # Keep custom/withdrawn module-owned files, but place each child by its independent ID.
            children={v['path'].name for v in old.values() if v['parent']==uid}
            copy_tree(prior['path'],dest,guard,skip=children)
            if uid.startswith('x4.'):
                info=valid_json((dest/'module.json').read_bytes());info['disabled']=True
                (dest/'module.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n')
    for uid in sorted(set(old)|set(stock)):
        if uid.split('.')[1]!='extension':continue
        guard();prior=old.get(uid);row=stock.get(uid)
        parent=prior['parent'] if prior else source_parents[row['root'].rsplit('/',1)[0]]
        folder=prior['path'].name if prior else Path(row['root']).name
        dest=destinations[parent]/folder
        if dest.exists():raise ValueError('extension_destination_collision: '+folder)
        if row:
            original=factory/Path(row['root']).parent.name/Path(row['root']).name
            dest.mkdir()
            for name in row['files']:copy_file(original/name,dest/name,guard)
            (dest/'data').mkdir(exist_ok=True)
            personal(uid,prior,dest,overrides,guard,previous)
        else:
            copy_tree(prior['path'],dest,guard)
            if uid.startswith('x4.'):
                info=valid_json((dest/'extension.json').read_bytes());info['disabled']=True
                (dest/'extension.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n')
    preserve_languages('x4.core',previous/'core',candidate/'core',overrides,guard,previous)
    overrides.finish()
    # Factory folder contains only the verified input and empty data dirs, not live files.
    import shutil
    shutil.rmtree(factory)
    return {uid:str(path.relative_to(candidate)) for uid,path in destinations.items()}
