"""Locate installed components without importing Manager or executing its files."""
import hashlib
import json
from pathlib import Path
import stat

from installer.verification import manifest as m

LAYOUTS={'printer_data\nservices\n','printer_data\nservices\nstate\n',
         'printer_data\nservices\nstate\nstorage\n','printer_data\nservices\nstate\nstorage\ndownload\n'}
EXTERNAL={'api','adapter','printer_data','installer','updater','uninstaller'}


def safe_path(base, relative):
    """Reject symlinks and special files at every existing path component."""
    path=base
    if path.is_symlink() or not path.is_dir() or path.resolve()!=path:
        raise ValueError('unsafe_installation_root')
    for part in Path(relative).parts:
        if part in ('','..','.') or part.startswith('/'):
            raise ValueError('unsafe_local_path')
        path=path/part
        try:
            mode=path.lstat().st_mode
        except FileNotFoundError:
            continue
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise ValueError('unsafe_local_path: '+str(path))
    return path


def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>4*1024*1024:
        raise ValueError('invalid_local_metadata')
    return json.loads(path.read_text(encoding='utf-8'))


def file_hash(path,limit=m.MAX_RELEASE,guard=None):
    if path.is_symlink() or not path.is_file():
        return None
    if path.stat().st_size>limit:return None
    h=hashlib.sha256();size=0
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(65536),b''):
            size+=len(chunk)
            if size>limit:return None
            if guard:guard()
            h.update(chunk)
    return h.hexdigest()


def staging_only(root):
    if not root.is_dir() or root.is_symlink() or root.resolve()!=root:return False
    for path in root.iterdir():
        if path.name not in ('download','temp') or path.is_symlink() or not path.is_dir():
            return False
    return True


class Inventory:
    def __init__(self, root):
        self.root=Path(root).absolute()
        self.app=self.root/'app'
        self.split=False
        self.paths={}
        self.versions={}
        self.exists=self.root.exists() or self.root.is_symlink()
        if not self.exists:
            return
        if self.root.is_symlink() or not self.root.is_dir() or self.root.resolve()!=self.root:
            raise ValueError('unsafe_installation_root')
        if not self.app.exists() and not self.app.is_symlink():
            if not staging_only(self.root):raise ValueError('unrecognized_installation')
            self.exists=False
            return
        marker=safe_path(self.app,'.split_runtime')
        if marker.is_file():
            layout=marker.read_text()
            if layout not in LAYOUTS:
                raise ValueError('unsupported_installation_layout')
            self.split=True
        else:
            raise ValueError('unsupported_installation_layout')
        # Read version information only; damaged metadata triggers verification/repair,
        # not implicit trust in an arbitrary installed program.
        try:
            info=read_json(safe_path(self.root,'installer/build_info.json'))
            for uid,key in (('x4.core','core_version'),('x4.api','api_version'),('x4.installer','installer_version')):
                version=info.get(key)
                m.version_key(version)
                self.versions[uid]=version
        except (OSError,ValueError,TypeError,AttributeError):
            pass
        for name in ('installer','updater','uninstaller'):
            self.record(safe_path(self.root,name+'/'+name+'.json'), 'x4.'+name)
        self.record(safe_path(self.app,'printer_detection/printer_detection.json'), 'x4.printer-detection')
        modules=safe_path(self.app,'core/modules')
        if modules.is_dir():
            for folder in sorted(modules.iterdir()):
                if folder.name.startswith('.') or folder.is_symlink() or not folder.is_dir():continue
                self.record(folder/'module.json')
                for extension in sorted(folder.iterdir()):
                    if extension.name.startswith('.') or extension.is_symlink() or not extension.is_dir():continue
                    self.record(extension/'extension.json')

    def record(self, path, expected=None):
        if not path.exists() and not path.is_symlink():return
        try:
            data=read_json(path)
            uid,version=data['id'],data['version']
            m.version_key(version)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return
        if not isinstance(uid,str) or not m.ID.fullmatch(uid) or expected and uid!=expected:
            return
        if uid in self.paths:raise ValueError('duplicate_local_component: '+uid)
        self.paths[uid]=path.parent
        self.versions[uid]=version

    def folder(self,row):
        uid=row['id']
        if uid=='x4.core':return self.app
        if uid in self.paths:return self.paths[uid]
        relative=row['root']
        if relative in EXTERNAL:return self.root/relative
        return self.app/relative

    def path(self,row,name):
        if not self.exists:return None
        folder=self.folder(row)
        if not folder.exists() and not folder.is_symlink():return None
        # Validate all existing ancestors, not just the leaf.
        relative=(folder/Path(name)).relative_to(self.root)
        return safe_path(self.root,relative)

    def source(self,row,name,guard=None):
        path=self.path(row,name)
        if path is None:return None
        checksum=row['files'][name]
        if file_hash(path,row['unpacked_size'],guard)==checksum:return path
        from installer.migration.overrides import factory_path
        return factory_path(self.app,row['id'],name,path,checksum)

    def matches(self,row,guard=None):
        if not self.exists:return False
        for name,checksum in row['files'].items():
            if guard:guard()
            if self.source(row,name,guard) is None:return False
        return True


def plan(catalog, inventory, guard=None):
    """Version precedence is numeric; newer versions block automatic replacement."""
    rows=m.validate(catalog)
    result=[]
    for uid,row in sorted(rows.items(),key=lambda x:(x[0]!='x4.installer',x[0])):
        local=inventory.versions.get(uid)
        same=inventory.matches(row,guard)
        if local is not None and m.version_key(local)>m.version_key(row['version']):
            state='newer'
        elif same:
            # Unversioned adapter/diagnostic data can be recognized by exact content.
            state='current' if local is None or local==row['version'] else 'update'
        elif not inventory.exists or not inventory.folder(row).is_dir():
            state='missing'
        elif local is not None and m.version_key(local)<m.version_key(row['version']):
            state='update'
        else:
            state='repair'
        result.append(dict(id=uid,installed=local,available=row['version'],state=state,
                           download=state in ('missing','repair','update') and not same,size=row['size']))
    for uid in sorted(set(inventory.versions)-set(rows)):
        result.append(dict(id=uid,installed=inventory.versions[uid],available=None,
                           state='withdrawn',download=False,size=0))
    return result
