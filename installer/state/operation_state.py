"""Persist installation checks and operation status separately from immutable code."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import tempfile

from installer.verification.local_inventory import safe_path, read_json


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def atomic_json(path,value):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=str(path.parent),delete=False) as out:
            tmp=Path(out.name);json.dump(value,out,ensure_ascii=False,sort_keys=True)
            out.flush();os.fsync(out.fileno())
        os.replace(str(tmp),str(path))
        fd=os.open(str(path.parent),os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if tmp is not None and tmp.exists():tmp.unlink()


class State:
    def __init__(self,root):
        self.folder=safe_path(Path(root).absolute(),'data/installer')
        if not self.folder.parent.is_dir():raise ValueError('missing_installer_state_storage')
        self.folder.mkdir(mode=0o700,exist_ok=True)
        self.path=safe_path(self.folder,'status.json')
        self.journal=safe_path(self.folder,'operations.jsonl')

    def read(self):
        if not self.path.exists():return {'last_check':None,'components':[],'operation':None}
        return read_json(self.path)

    def checked(self,components,release):
        value=self.read();value.update(last_check=timestamp(),components=components,release=release)
        atomic_json(self.path,value)
        return value

    def verified(self,components):
        value=self.read();value.update(last_verification=timestamp(),components=components)
        atomic_json(self.path,value)
        return value

    def update(self,operation,phase,component=None,done=None,total=None,error=None):
        value=self.read()
        entry=dict(operation=operation,phase=phase,component=component,done=done,total=total,error=error,at=timestamp())
        value['operation']=entry
        atomic_json(self.path,value)
        # Only structured status, not command output or credentials. Bound log size.
        if self.journal.exists() and self.journal.stat().st_size>524288:
            old=safe_path(self.folder,'operations.previous.jsonl')
            os.replace(str(self.journal),str(old))
        flags=os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW
        fd=os.open(str(self.journal),flags,0o600)
        with os.fdopen(fd,'a',encoding='utf-8') as out:
            out.write(json.dumps(entry,ensure_ascii=False)+'\n')
        return value


@contextmanager
def exclusive(root):
    """Share the existing workspace/maintenance lock; also serialize fresh installs."""
    root=Path(root).absolute()
    handles=[]
    try:
        targets=[root.parent]
        if root.exists() or root.is_symlink():
            if root.is_symlink() or root.resolve()!=root:raise ValueError('unsafe_installation_root')
            targets.append(root)
            temp=safe_path(root,'temp')
            if temp.is_dir():
                file=safe_path(temp,'.lock')
                fd=os.open(str(file),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
                handles.append(fd)
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for folder in targets:
            fd=os.open(str(folder),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            handles.append(fd)
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        for fd in reversed(handles):os.close(fd)
