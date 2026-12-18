"""Remove only recorded, unmodified API and adapter files as the workspace owner."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys


def remove(root):
    owner = root.stat()
    if os.geteuid()==0:
        if not owner.st_uid:
            raise ValueError('Expected an unprivileged workspace')
        os.setgroups([])
        os.setgid(owner.st_gid)
        os.setuid(owner.st_uid)
    app = root/'app'
    if app.is_symlink() or not (app/'.split_runtime').is_file():
        return
    manifest = app/'core/runtime_files.json'
    if manifest.resolve()!=manifest or manifest.stat().st_size>1048576:
        raise ValueError('Invalid runtime file list')
    files = json.loads(manifest.read_text())
    directories = set()
    for relative,digest in files.items():
        name = Path(relative)
        if name.is_absolute() or '..' in name.parts or len(name.parts)<2 or name.parts[0] not in ('api','adapter'):
            raise ValueError('Unexpected runtime path')
        path = root/name
        if path.resolve()!=path:
            continue
        directories.update(parent for parent in path.parents if root in parent.parents)
        try:
            before = path.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_size>4194304:
                continue
            after_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            current = path.lstat()
            if (after_hash==digest and os.path.samestat(before,current)
                    and before.st_ctime_ns==current.st_ctime_ns):
                path.unlink()
        except FileNotFoundError:
            continue
    for directory in sorted(directories,key=lambda d:len(d.parts),reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


if __name__=='__main__':
    remove(Path(sys.argv[1]))
