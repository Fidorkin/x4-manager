"""Local filesystem primitives for a durable, same-filesystem switch."""
import ctypes
import os
from pathlib import Path
import stat


def identity(path):
    try:info=path.lstat()
    except FileNotFoundError:return None
    if not stat.S_ISDIR(info.st_mode) or path.resolve()!=path:
        raise ValueError('unsafe_directory: '+str(path))
    return [info.st_dev,info.st_ino]


def sync_dir(path):
    fd=os.open(str(path),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)


def rename(source,target,exchange=False):
    """Never fall back to a multi-step, non-atomic directory replacement."""
    fn=ctypes.CDLL(None,use_errno=True).renameat2
    fn.argtypes=(ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint)
    fn.restype=ctypes.c_int
    if fn(-100,os.fsencode(source),-100,os.fsencode(target),2 if exchange else 1):
        raise OSError(ctypes.get_errno(),'atomic_directory_rename_failed')
    sync_dir(source.parent)
    if target.parent!=source.parent:sync_dir(target.parent)


def checked_tree(folder,guard):
    """Walk only regular files and real directories, rejecting links/devices."""
    if identity(folder) is None:raise FileNotFoundError(str(folder))
    def walk(path):
        for entry in sorted(path.iterdir()):
            guard();mode=entry.lstat().st_mode
            if stat.S_ISDIR(mode):
                yield entry,True
                yield from walk(entry)
            elif stat.S_ISREG(mode):yield entry,False
            else:raise ValueError('unsafe_file: '+str(entry))
    yield from walk(folder)


def copy_file(source,target,guard):
    target.parent.mkdir(parents=True,exist_ok=True)
    src=os.open(str(source),os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(src,'rb') as raw:
        before=os.fstat(raw.fileno())
        if not stat.S_ISREG(before.st_mode):raise ValueError('unsafe_file')
        with target.open('xb') as out:
            for block in iter(lambda:raw.read(65536),b''):
                guard();out.write(block)
            out.flush();os.fsync(out.fileno())
        after=os.fstat(raw.fileno())
        if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
            raise ValueError('personal_file_changed_during_copy')
        os.chmod(str(target),stat.S_IMODE(before.st_mode)&0o777)


def copy_tree(source,target,guard,skip=()):
    if identity(source) is None:raise FileNotFoundError(str(source))
    target.mkdir(exist_ok=True,parents=True)
    for path,isdir in checked_tree(source,guard):
        rel=path.relative_to(source)
        if rel.parts[0] in skip:continue
        dest=target/rel
        if isdir:dest.mkdir(exist_ok=True)
        else:copy_file(path,dest,guard)


def sync_tree(folder,guard):
    dirs=[folder]
    for path,isdir in checked_tree(folder,guard):
        if isdir:dirs.append(path)
        else:
            fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW)
            try:os.fsync(fd)
            finally:os.close(fd)
    for path in reversed(dirs):guard();sync_dir(path)
