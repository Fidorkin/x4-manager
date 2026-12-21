"""Explicit data-only overrides and verified factory copies for component reuse.

The receipt is not a security signature. It never authorizes executable files;
factory bytes are accepted only if they match the trusted release catalog.
"""
import json
from pathlib import Path
import re

from installer.verification import manifest as m

RECEIPT='.online-overrides.json'
FACTORY='.online-factory'


def permitted(uid,name):
    if uid=='x4.core':return bool(re.fullmatch(r'core/languages/[a-z]{2}\.json',name))
    if uid.startswith(('x4.module.','x4.extension.')):
        kind=uid.split('.')[1]
        return name==kind+'.json' or bool(re.fullmatch(r'languages/[a-z]{2}\.json',name))
    return False


def valid_json(raw):
    if len(raw)>1048576:raise ValueError('override_too_large')
    data=json.loads(raw.decode('utf-8'))
    if not isinstance(data,dict):raise ValueError('invalid_override')
    return data


def validate_override(uid,name,before,after):
    if not permitted(uid,name):raise ValueError('unsupported_override')
    base,local=valid_json(before),valid_json(after)
    if name in ('module.json','extension.json'):
        if local.get('disabled',False) not in (True,False) or type(local.get('disabled',False)) is not bool:
            raise ValueError('invalid_disabled_flag')
        base.pop('disabled',None);local.pop('disabled',None)
        if base!=local:raise ValueError('metadata_override_is_not_disabled_flag')


def key(uid,name):return uid+'/'+name


class Overrides:
    def __init__(self,app):
        self.app=app;self.entries={}

    def write(self,uid,name,path,after):
        before=path.read_bytes()
        if before==after:return
        validate_override(uid,name,before,after)
        key_=key(uid,name)
        base=self.app/FACTORY/key_;base.parent.mkdir(parents=True,exist_ok=True)
        with base.open('xb') as out:out.write(before)
        path.write_bytes(after)
        self.entries[key_]={'factory':m.digest(before),'local':m.digest(after)}

    def finish(self):
        if self.entries:
            (self.app/RECEIPT).write_text(json.dumps(self.entries,sort_keys=True,indent=2)+'\n')


def factory_path(app,uid,name,live,checksum):
    """Return verified canonical bytes for a previously recorded valid override."""
    if not permitted(uid,name) or live is None or live.is_symlink() or not live.is_file():return None
    from installer.verification.local_inventory import safe_path,read_json,file_hash
    try:
        receipt=read_json(safe_path(app,RECEIPT));key_=key(uid,name)
        row=receipt[key_]
        if not isinstance(row,dict) or set(row)!={'factory','local'} or row['factory']!=checksum:return None
        if live.stat().st_size>1048576 or file_hash(live,1048576)!=row['local']:return None
        base=safe_path(app,FACTORY+'/'+key_)
        if file_hash(base,1048576)!=checksum:return None
        validate_override(uid,name,base.read_bytes(),live.read_bytes())
        return base
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return None
