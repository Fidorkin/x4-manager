"""Validate the release catalog before inspecting or writing any candidate files."""
import hashlib
import json
import re
from pathlib import PurePosixPath

SCHEMA = 2
MAX_MANIFEST = 4 * 1024 * 1024
MAX_PACKAGE = 32 * 1024 * 1024
MAX_RELEASE = 128 * 1024 * 1024
VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(dev|test|rc)(?:[.-]([0-9]+))?)?')
ID = re.compile(r'x4\.(?:core|api|adapter|printer-data|printer-detection|installer|updater|uninstaller|(?:module|extension)\.[a-z0-9][a-z0-9._-]{0,80})')
SHA = re.compile(r'[a-f0-9]{64}')
REQUIRED = {'x4.core','x4.api','x4.adapter','x4.printer-data','x4.installer',
            'x4.uninstaller','x4.module.home','x4.module.settings'}
RESERVED = {'data','logs','temp','trash','backups','__pycache__'}
ROOTS = {'x4.core':'core','x4.api':'api','x4.adapter':'adapter','x4.printer-data':'printer_data',
         'x4.printer-detection':'printer_detection','x4.installer':'installer','x4.updater':'updater','x4.uninstaller':'uninstaller'}


def version_key(value):
    m = VERSION.fullmatch(value) if isinstance(value,str) and len(value)<=64 else None
    if not m:
        raise ValueError('invalid_version')
    return tuple(map(int,m.groups()[:3])) + ({'dev':0,'test':1,'rc':2,None:3}[m[4]],int(m[5] or 0))


def digest(value):
    return hashlib.sha256(value).hexdigest()


def file_name(name):
    if (not isinstance(name,str) or not name or len(name)>1024 or '\\' in name or '\x00' in name
            or any(not re.fullmatch(r'[A-Za-z0-9_.-]+',part) or part in ('.','..')
                   or (part.startswith('.') and part != '.defaults.json')
                   or part in RESERVED for part in name.split('/'))):
        raise ValueError('invalid_package_path')
    return PurePosixPath(name)


def validate_path(uid, root):
    parts = file_name(root).parts
    if uid in ROOTS:
        if root != ROOTS[uid]:
            raise ValueError('wrong_component_root')
    elif uid.startswith('x4.module.'):
        if len(parts)!=3 or parts[:2]!=('core','modules'):
            raise ValueError('wrong_module_root')
        fixed={'x4.module.home':'Home','x4.module.settings':'Settings'}
        if (uid in fixed and parts[-1]!=fixed[uid]) or (parts[-1] in fixed.values() and uid not in fixed):
            raise ValueError('wrong_fixed_root')
    elif len(parts)!=4 or parts[:2]!=('core','modules'):
        raise ValueError('wrong_extension_root')


def artifact_name(uid, version, sha):
    return uid+'-'+version+'-'+sha+'.zip'


def validate(data):
    if (not isinstance(data,dict) or set(data)!={'schema','release','components'} or
            type(data['schema']) is not int or data['schema'] not in (1,SCHEMA)):
        raise ValueError('unsupported_catalog')
    version_key(data['release'])
    rows = data['components']
    if not isinstance(rows,list) or not 1<=len(rows)<=256:
        raise ValueError('invalid_components')
    seen, roots, targets = {}, set(), set()
    total=0
    unpacked_total=0
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={'id','version','root','sha256','size','unpacked_size','files','requires'}):
            raise ValueError('invalid_component')
        uid = row['id']
        if not isinstance(uid,str) or not ID.fullmatch(uid) or uid in seen:
            raise ValueError('invalid_component_id')
        version_key(row['version'])
        sha = row['sha256']
        if not isinstance(sha,str) or not SHA.fullmatch(sha):
            raise ValueError('invalid_digest')
        if type(row['size']) is not int or not 0<row['size']<=MAX_PACKAGE:
            raise ValueError('invalid_size')
        total+=row['size']
        if type(row['unpacked_size']) is not int or not 0<row['unpacked_size']<=MAX_RELEASE:
            raise ValueError('invalid_unpacked_size')
        unpacked_total+=row['unpacked_size']
        root=row['root']
        if uid == 'x4.core':
            if root != 'core':
                raise ValueError('wrong_core_root')
        else:
            validate_path(uid,root)
        if root in roots:
            raise ValueError('duplicate_component_root')
        roots.add(root)
        checksums=row['files']
        if not isinstance(checksums,dict) or not 1<=len(checksums)<=4096:
            raise ValueError('invalid_file_index')
        if uid == 'x4.printer-detection' and set(checksums) != {'printer_detection.json','table.json','history.json'}:
            raise ValueError('invalid_detection_package')
        for name,checksum in checksums.items():
            path=file_name(name)
            if not isinstance(checksum,str) or not SHA.fullmatch(checksum):
                raise ValueError('invalid_file_digest')
            # Core owns the shell and top-level immutable files, not nested cards.
            if uid=='x4.core':
                if path.parts[0] != 'core' and name != 'manager-cards.json':
                    raise ValueError('invalid_core_file')
                if path.parts[:2]==('core','modules'):
                    raise ValueError('module_file_in_core')
                target=name
            else:
                target=root+'/'+name
                if uid.startswith('x4.module.') and len(path.parts)>1 and path.name=='extension.json':
                    raise ValueError('extension_in_module')
            if target in targets:
                raise ValueError('overlapping_components')
            targets.add(target)
        if not isinstance(row['requires'],dict) or len(row['requires'])>32:
            raise ValueError('invalid_dependencies')
        for dependency, version in row['requires'].items():
            if not isinstance(dependency,str) or not ID.fullmatch(dependency) or dependency==uid:
                raise ValueError('invalid_dependency')
            version_key(version)
        seen[uid]=row
    if total>MAX_RELEASE or unpacked_total>MAX_RELEASE or not REQUIRED <= set(seen):
        raise ValueError('incomplete_or_oversized_release')
    if (data['schema']==1) != ('x4.updater' in seen):
        raise ValueError('invalid_updater_layout')
    installer_version = seen['x4.installer']['version']
    if installer_version != data['release']:
        # A data-only publication has its own monotonically increasing catalog
        # identity; the installer bytes and its component version stay intact.
        if ('x4.printer-detection' not in seen or data['schema'] != SCHEMA
                or version_key(installer_version) > version_key(data['release'])):
            raise ValueError('installer_release_mismatch')
    done=set()
    def visit(uid, stack):
        if uid in done:return
        if uid in stack:
            raise ValueError('cyclic_dependency')
        for dep, version in seen[uid]['requires'].items():
            if dep not in seen or seen[dep]['version']!=version:
                raise ValueError('unsatisfied_dependency')
            visit(dep,stack|{uid})
        done.add(uid)
    for uid in seen:
        visit(uid,set())
    for target in targets:
        if any(parent.as_posix() in targets for parent in PurePosixPath(target).parents):
            raise ValueError('file_directory_collision')
    for uid,row in seen.items():
        if uid.startswith('x4.extension.') and not any(m.startswith('x4.module.') and
                row['root'].rsplit('/',1)[0]==parent['root'] for m,parent in seen.items()):
            raise ValueError('missing_parent_module')
    return seen


def parse(raw):
    if len(raw)>MAX_MANIFEST:
        raise ValueError('catalog_too_large')
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError('duplicate_catalog_key')
            result[key]=value
        return result
    data=json.loads(raw.decode('utf-8'),object_pairs_hook=unique)
    validate(data)
    return data
