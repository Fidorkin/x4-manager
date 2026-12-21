"""Remove only recorded, unmodified API, adapter, diagnostic and service files as the workspace owner."""
import hashlib
import fcntl
import ipaddress
import json
import os
import re
from pathlib import Path
import stat
import subprocess
import sys


STORAGE_MARKER = 'printer_data\nservices\nstate\nstorage\n'
DOWNLOAD_MARKER = STORAGE_MARKER+'download\n'


def become_owner(root):
    owner=root.stat()
    if os.geteuid()==0:
        if not owner.st_uid:
            raise ValueError('Expected an unprivileged workspace')
        os.setgroups([])
        os.setgid(owner.st_gid)
        os.setuid(owner.st_uid)
    if os.geteuid()!=owner.st_uid:
        raise ValueError('Unexpected workspace owner')


def owned_directory(root,path):
    if path.resolve()!=path or not path.is_dir() or os.path.ismount(str(path)):
        raise ValueError('Unsafe managed storage: '+str(path))
    st=path.stat()
    owner=root.stat()
    if st.st_uid!=owner.st_uid or st.st_dev!=owner.st_dev:
        raise ValueError('Unexpected storage owner or filesystem: '+str(path))
    with open('/proc/self/mountinfo',encoding='utf8') as stream:
        for line in stream:
            name=re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),line.split()[4])
            mount=Path(name)
            if mount==path or path in mount.parents:
                raise ValueError('Mounted directory in managed storage: '+str(mount))
    return path


def remove_tree(root,path):
    if path.exists() or path.is_symlink():
        owned_directory(root,path)
        subprocess.run(['/usr/bin/rm','-rf','--one-file-system','--',str(path)],check=True)


def storage_layout(root):
    app=root/'app'
    marker=app/'.split_runtime'
    return not app.is_symlink() and not marker.is_symlink() and marker.is_file() and marker.read_text() in (STORAGE_MARKER,DOWNLOAD_MARKER)


def component_backups(root,remove_app):
    if not storage_layout(root):
        return
    parent=owned_directory(root,root/'backups')
    folder=owned_directory(root,parent/'components')
    if remove_app:
        remove_tree(root,folder)
        if not any(parent.iterdir()):
            parent.rmdir()
    else:
        # Component operations use the same lock. Keep the active directory itself.
        lock=owned_directory(root,root/'temp')/'.lock'
        fd=os.open(str(lock),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for item in folder.iterdir():
                if item.is_dir() and not item.is_symlink():
                    remove_tree(root,item)
                elif item.is_file() or item.is_symlink():
                    item.unlink()
                else:
                    raise ValueError('Unexpected backup entry: '+str(item))
        finally:
            os.close(fd)


def empty_downloads(root,drop=False):
    marker=root/'app/.split_runtime'
    if marker.is_symlink() or not marker.is_file() or marker.read_text()!=DOWNLOAD_MARKER:
        return
    folder=owned_directory(root,root/'download')
    fd=os.open(str(folder),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for item in folder.iterdir():
            if item.is_dir() and not item.is_symlink():
                remove_tree(root,item)
            elif item.is_file() or item.is_symlink():
                item.unlink()
            else:
                raise ValueError('Unexpected download entry: '+str(item))
        if drop:
            folder.rmdir()
    finally:
        os.close(fd)


def snapshot_backups(root):
    # Only recognized snapshot names; never clear arbitrary sibling folders.
    parent=root/'backups'
    if not parent.exists() and not parent.is_symlink():
        return
    owned_directory(root,parent)
    for path in parent.iterdir():
        if re.fullmatch(r'app-backup[.][0-9a-f]{32}',path.name):
            remove_tree(root,path)
    versions=parent/'app'
    if versions.exists() or versions.is_symlink():
        owned_directory(root,versions)
        for version in versions.iterdir():
            if len(version.name)>80 or not re.fullmatch(r'[0-9]+[.][0-9]+[.][0-9]+(?:-[a-z0-9.-]+)?',version.name):
                continue
            owned_directory(root,version)
            for path in version.iterdir():
                if re.fullmatch(r'app-backup[.][0-9a-f]{32}',path.name):
                    remove_tree(root,path)
            if not any(version.iterdir()):
                version.rmdir()
        if not any(versions.iterdir()):
            versions.rmdir()
    user=parent/'user'
    if user.exists() or user.is_symlink():
        owned_directory(root,user)
        for path in user.iterdir():
            if re.fullmatch(r'user-backup[.][0-9a-f]{32}[.]zip|[.]user-backup[.][0-9a-f]{32}[.]tmp',path.name):
                if path.is_symlink() or not path.is_file():
                    raise ValueError('Unexpected user backup entry: '+str(path))
                path.unlink()
            elif re.fullmatch(r'[.]restore[.][0-9a-f]{32}',path.name):
                remove_tree(root,path)
        if not any(user.iterdir()):
            user.rmdir()
    if not any(parent.iterdir()):
        parent.rmdir()


def remove(root,action='app'):
    become_owner(root)
    if (root/'.x4-switch.json').exists() or (root/'.x4-switch.json').is_symlink():
        raise ValueError('Finish pending switch or restore first')
    if action=='backups':
        component_backups(root,False)
        snapshot_backups(root)
        return
    if action=='snapshots':
        snapshot_backups(root)
        return
    if action in ('downloads','downloads-remove'):
        empty_downloads(root,action=='downloads-remove')
        return
    if action not in ('app','app-backups'):
        raise ValueError('Unknown cleanup action')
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
    if layout not in ('','printer_data\n','printer_data\nservices\n','printer_data\nservices\nstate\n',STORAGE_MARKER,DOWNLOAD_MARKER):
        raise ValueError('Unknown runtime layout')
    if layout in (STORAGE_MARKER,DOWNLOAD_MARKER):
        for name in ('data','logs','temp','trash'):
            owned_directory(root,root/name)
        if action=='app-backups':
            owned_directory(root,root/'backups/components')
    allowed = ('api','adapter')
    if layout in ('printer_data\n','printer_data\nservices\n','printer_data\nservices\nstate\n',STORAGE_MARKER,DOWNLOAD_MARKER):
        diagnostic = app/'core/printer_data_files.json'
        if diagnostic.resolve()!=diagnostic or diagnostic.stat().st_size>1048576:
            raise ValueError('Invalid diagnostic file list')
        extra = json.loads(diagnostic.read_text())
        if any(Path(name).parts[:1]!=('printer_data',) for name in extra):
            raise ValueError('Unexpected diagnostic path')
        files.update(extra)
        allowed += ('printer_data',)
    if layout in ('printer_data\nservices\n','printer_data\nservices\nstate\n',STORAGE_MARKER,DOWNLOAD_MARKER):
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
    if layout in ('printer_data\nservices\nstate\n',STORAGE_MARKER,DOWNLOAD_MARKER):
        for name in ('installer/.server-mode','updater/.server-mode','uninstaller/.uninstall-client'):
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
    if layout in (STORAGE_MARKER,DOWNLOAD_MARKER):
        if action=='app-backups':
            component_backups(root,True)
        for name in ('data','logs','temp','trash'):
            remove_tree(root,root/name)
    for directory in sorted(directories,key=lambda d:len(d.parts),reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


if __name__=='__main__':
    remove(Path(sys.argv[1]),sys.argv[2] if len(sys.argv)>2 else 'app')
