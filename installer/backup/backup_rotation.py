"""Conservative cleanup: only remove a verified duplicate, never unique user files."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat

from installer.recovery.fs_ops import checked_tree,identity,rename,sync_dir
from installer.verification.local_inventory import read_json
from installer.downloader.transport import check_now, require_online

PATTERN=re.compile(r'online-backup\.[a-f0-9]{32}')


def fingerprint(slot,guard):
    if not PATTERN.fullmatch(slot.name):raise ValueError('not_online_backup')
    receipt=read_json(slot/'receipt.json')
    if receipt.get('operation')!='online-update-v1' or receipt.get('previous')!=identity(slot/'app'):
        raise ValueError('unrecognized_backup')
    h=hashlib.sha256()
    for path,isdir in checked_tree(slot,guard):
        if path==slot/'receipt.json':continue
        rel=path.relative_to(slot).as_posix()
        mode=stat.S_IMODE(path.stat().st_mode)
        digest=None;size=0
        if not isdir:
            fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW)
            with os.fdopen(fd,'rb') as f:
                before=os.fstat(f.fileno());file_hash=hashlib.sha256()
                for block in iter(lambda:f.read(65536),b''):
                    guard();size+=len(block);file_hash.update(block)
                after=os.fstat(f.fileno())
                if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                    raise ValueError('backup_changed_during_verification')
                digest=file_hash.hexdigest()
        # Hash framed entries with per-file digests, not ambiguous concatenated contents.
        h.update(json.dumps([rel,isdir,mode,size,digest],ensure_ascii=True).encode()+b'\n')
    return h.digest()


def rotate(latest,online,guard):
    """Keep the immediately previous version and every unique older snapshot.

    Compare all files, including unrecognized and private content. Only exact
    redundant backups can be discarded. Never walk other backup namespaces.
    """
    latest=Path(latest);removed=[]
    def boundary():
        require_online(online);check_now(guard)
    boundary()
    older=[x for x in sorted(latest.parent.iterdir()) if x!=latest and PATTERN.fullmatch(x.name) and not x.is_symlink() and x.is_dir()]
    if not older:return removed
    reference=fingerprint(latest,guard)
    for old in older:
        boundary()
        if old==latest or not PATTERN.fullmatch(old.name) or old.is_symlink() or not old.is_dir():continue
        try:
            if fingerprint(old,guard)!=reference:continue
        except (OSError,ValueError,TypeError):continue
        # The complete verified previous snapshot remains untouched. Move the
        # redundant one atomically, then discard it; no partially removed backup
        # is ever advertised as a rollback slot.
        boundary()
        retire=old.parent/('.redundant-'+old.name)
        if retire.exists() or retire.is_symlink():continue
        rename(old,retire)
        shutil.rmtree(retire);sync_dir(retire.parent)
        removed.append(old.name)
    return removed
