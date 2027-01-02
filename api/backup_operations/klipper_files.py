"""Local Klipper config copies and verified moves; no writes to active settings."""
from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

AUTOMATIC = re.compile(r'printer-\d{8}_\d{6}\.cfg')
STORED = re.compile(r'printer-\d{8}_\d{6}(?:_[1-9]\d*)?\.cfg')
SNAPSHOT = re.compile(r'\d{4}-\d{2}-\d{2}\.\d{2}-\d{2}-\d{2}(?:_[1-9]\d*)?')
CHUNK = 65536


def directory(path, create=False):
    if create:
        path.mkdir(mode=0o700,exist_ok=True)
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path.resolve()!=path:
        raise ValueError('unsafe_directory')
    return path


def storage(root, create=False):
    parent=root/'backups'
    if not create and not parent.exists() and not parent.is_symlink():
        return parent/'klipper_config'
    directory(parent,create)
    if parent.stat().st_uid!=os.geteuid() or parent.stat().st_mode&0o022:
        raise ValueError('unsafe_backup_directory')
    folder=parent/'klipper_config'
    if create or folder.exists() or folder.is_symlink():
        directory(folder,create)
        info=folder.lstat()
        if info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise ValueError('unsafe_backup_directory')
    return folder


def printer_storage(folder,create=False):
    path=folder/'printer-cfg'
    if create or path.exists() or path.is_symlink():
        directory(path,create)
        if path.stat().st_uid!=os.geteuid() or path.stat().st_mode&0o077:
            raise ValueError('unsafe_backup_directory')
    return path


def regular(path):
    return stat.S_ISREG(path.lstat().st_mode)


def selected(source):
    return sorted(p for p in source.iterdir() if AUTOMATIC.fullmatch(p.name) and regular(p))


def signature(info):
    return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)


def read_regular(path):
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('not_regular_file')
        return os.fdopen(fd,'rb')
    except BaseException:
        os.close(fd)
        raise


def digest(path,guard=lambda:None):
    h=hashlib.sha256()
    with read_regular(path) as src:
        before=signature(os.fstat(src.fileno()))
        while True:
            guard()
            data=src.read(CHUNK)
            if not data:break
            h.update(data)
        if before!=signature(os.fstat(src.fileno())) or before!=signature(path.lstat()):
            raise RuntimeError('source_changed')
    return h.hexdigest(),before


def metadata(source,target,info,link=False):
    # copy2/copystat alone never preserves UID/GID.
    other=target.lstat()
    if (info.st_uid,info.st_gid)!=(other.st_uid,other.st_gid):
        os.chown(str(target),info.st_uid,info.st_gid,follow_symlinks=not link)
    shutil.copystat(str(source),str(target),follow_symlinks=not link)
    if not link:
        os.chmod(str(target),stat.S_IMODE(info.st_mode))


def copy_regular(source,dest,guard):
    with read_regular(source) as src:
        info=os.fstat(src.fileno())
        before=signature(info)
        h=hashlib.sha256()
        fd=os.open(str(dest),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,'wb') as out:
                while True:
                    guard()
                    block=src.read(CHUNK)
                    if not block:break
                    out.write(block);h.update(block)
                out.flush()
                if signature(os.fstat(src.fileno()))!=before or signature(source.lstat())!=before:
                    raise RuntimeError('source_changed')
                os.fsync(out.fileno())
            metadata(source,dest,info)
            if digest(dest,guard)[0]!=h.hexdigest() or signature(source.lstat())!=before:
                raise RuntimeError('copy_verification_failed')
            return h.hexdigest(),before
        except BaseException:
            dest.unlink()
            raise


def copy_tree(source,dest,guard,top=True):
    directory(source)
    info=source.lstat()
    for entry in sorted(source.iterdir()):
        guard()
        target=dest/entry.name
        st=entry.lstat()
        if stat.S_ISLNK(st.st_mode):
            os.symlink(os.readlink(str(entry)),str(target))
            metadata(entry,target,st,link=True)
        elif stat.S_ISDIR(st.st_mode):
            if st.st_dev!=info.st_dev or os.path.ismount(str(entry)):
                raise ValueError('mounted_config_directory')
            target.mkdir(mode=0o700)
            copy_tree(entry,target,guard,top=False)
            metadata(entry,target,st)
        elif stat.S_ISREG(st.st_mode):
            if top and AUTOMATIC.fullmatch(entry.name):
                continue
            copy_regular(entry,target,guard)
        else:
            raise ValueError('unsupported_config_entry')
    if signature(source.lstat())!=signature(info):
        raise RuntimeError('source_changed')


def snapshot(source,folder,guard,now=None):
    guard()
    stem=(now or datetime.now()).strftime('%Y-%m-%d.%H-%M-%S')
    name=stem
    index=1
    while os.path.lexists(str(folder/name)):
        name=stem+'_'+str(index);index+=1
    tmp=Path(tempfile.mkdtemp(prefix='.copy_',dir=str(folder)))
    try:
        copy_tree(source,tmp,guard)
        guard()
        # A normal error never exposes a partially copied directory under a dated name.
        if os.path.lexists(str(folder/name)):
            raise FileExistsError(name)
        tmp.rename(folder/name)
    finally:
        if tmp.exists():
            shutil.rmtree(str(tmp))
    return {'name':name}


def sync_stored(path,identity):
    with read_regular(path) as stream:
        if signature(os.fstat(stream.fileno()))!=identity:
            raise RuntimeError('stored_file_changed')
        os.fsync(stream.fileno())
    fd=os.open(str(path.parent),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)


def move_automatic(source,target,guard):
    counts={'moved':0,'duplicates':0,'renamed':0,'errors':0}
    for path in selected(source):
        guard()
        try:
            wanted,before=digest(path,guard)
            stem=path.stem
            # Include suffixed copies; a repeated collision must not create another copy.
            alternatives=sorted(p for p in target.iterdir()
                                if p.name==path.name or re.fullmatch(re.escape(stem)+r'_[1-9]\d*\.cfg',p.name))
            duplicate=None
            for other in alternatives:
                if regular(other) and digest(other,guard)[0]==wanted:
                    duplicate=other;break
            if duplicate is not None:
                saved,identity=digest(duplicate,guard)
                if saved!=wanted or signature(duplicate.lstat())!=identity:
                    raise RuntimeError('stored_file_changed')
                sync_stored(duplicate,identity)
                guard()
                if signature(duplicate.lstat())!=identity or signature(path.lstat())!=before:
                    raise RuntimeError('source_changed')
                path.unlink()
                counts['duplicates']+=1
                continue
            dest=target/path.name;index=1
            while os.path.lexists(str(dest)):
                dest=target/(stem+'_'+str(index)+'.cfg');index+=1
            copy_hash,copy_before=copy_regular(path,dest,guard)
            if copy_hash!=wanted or before!=copy_before:
                raise RuntimeError('source_changed')
            guard()
            saved,identity=digest(dest,guard)
            if signature(path.lstat())!=before or saved!=wanted:
                raise RuntimeError('copy_verification_failed')
            sync_stored(dest,identity)
            guard()
            if signature(dest.lstat())!=identity or signature(path.lstat())!=before:
                raise RuntimeError('source_changed')
            path.unlink()
            counts['moved']+=1
            counts['renamed']+=dest.name!=path.name
        except (OSError,ValueError):
            counts['errors']+=1
    return counts


def tree_bytes(path):
    total=0
    for root,dirs,files in os.walk(str(path),followlinks=False):
        for name in dirs+files:
            st=(Path(root)/name).lstat()
            if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
                total+=st.st_size
    return total


def listing(source,folder):
    current=selected(source)
    stored=printer_storage(folder)
    moved=[p for p in stored.iterdir() if STORED.fullmatch(p.name) and regular(p)] if stored.is_dir() else []
    snapshots=sorted(p for p in folder.iterdir() if SNAPSHOT.fullmatch(p.name) and
                     not p.is_symlink() and p.is_dir()) if folder.is_dir() else []
    return {'snapshots':{'count':len(snapshots),'bytes':sum(tree_bytes(p) for p in snapshots),
                         'last':snapshots[-1].name if snapshots else None},
            'current':{'count':len(current),'bytes':sum(p.lstat().st_size for p in current)},
            'stored':{'count':len(moved),'bytes':sum(p.lstat().st_size for p in moved)}}
