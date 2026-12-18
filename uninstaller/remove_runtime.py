"""Remove only recorded, unmodified API, adapter, diagnostic and service files as the workspace owner."""
import hashlib
import ipaddress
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
    marker = app/'.split_runtime'
    if marker.is_symlink():
        raise ValueError('Unsafe runtime marker')
    layout = marker.read_text()
    if layout not in ('','printer_data\n','printer_data\nservices\n','printer_data\nservices\nstate\n'):
        raise ValueError('Unknown runtime layout')
    allowed = ('api','adapter')
    if layout in ('printer_data\n','printer_data\nservices\n','printer_data\nservices\nstate\n'):
        diagnostic = app/'core/printer_data_files.json'
        if diagnostic.resolve()!=diagnostic or diagnostic.stat().st_size>1048576:
            raise ValueError('Invalid diagnostic file list')
        extra = json.loads(diagnostic.read_text())
        if any(Path(name).parts[:1]!=('printer_data',) for name in extra):
            raise ValueError('Unexpected diagnostic path')
        files.update(extra)
        allowed += ('printer_data',)
    if layout in ('printer_data\nservices\n','printer_data\nservices\nstate\n'):
        manifest = app/'core/service_files.json'
        if manifest.resolve()!=manifest or manifest.stat().st_size>1048576:
            raise ValueError('Invalid service file list')
        extra = json.loads(manifest.read_text())
        service_dirs = ('installer','updater','uninstaller')
        if any(not Path(name).parts or Path(name).parts[0] not in service_dirs for name in extra):
            raise ValueError('Unexpected service path')
        files.update(extra)
        allowed += service_dirs
    directories = set()
    for relative,digest in files.items():
        name = Path(relative)
        if name.is_absolute() or '..' in name.parts or len(name.parts)<2 or name.parts[0] not in allowed:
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
    if layout == 'printer_data\nservices\nstate\n':
        for name in ('updater/.server-mode','uninstaller/.uninstall-client'):
            path=root/name
            if path.resolve()!=path:
                continue
            try:
                before=path.lstat()
                if not stat.S_ISREG(before.st_mode) or before.st_size>4096:
                    continue
                value=path.read_text()
                if path.name=='.server-mode':
                    valid=value.strip() in ('offline','online')
                else:
                    record=json.loads(value)
                    valid=isinstance(record,dict) and set(record)=={'address'} and str(ipaddress.IPv4Address(record['address']))==record['address']
                current=path.lstat()
                if valid and os.path.samestat(before,current) and before.st_ctime_ns==current.st_ctime_ns:
                    path.unlink()
            except (FileNotFoundError,ValueError,TypeError,KeyError,UnicodeError):
                continue
    for directory in sorted(directories,key=lambda d:len(d.parts),reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


if __name__=='__main__':
    remove(Path(sys.argv[1]))
