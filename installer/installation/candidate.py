"""Prepare a complete verified candidate without changing the live installation."""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
import zipfile

from installer.verification import manifest as m
from installer.verification.local_inventory import file_hash, plan
from installer.downloader.transport import fetch_package, require_online, check_now

def extract(row, archive, candidate, guard):
    if archive.stat().st_size!=row['size'] or file_hash(archive)!=row['sha256']:
        raise ValueError('package_checksum_mismatch')
    index=row['files']
    with zipfile.ZipFile(str(archive)) as z:
        members=z.infolist()
        if (len(members)!=len(index) or set(item.filename for item in members)!=set(index)
                or sum(item.file_size for item in members)!=row['unpacked_size']):
            raise ValueError('unexpected_archive_contents')
        for item in members:
            guard()
            name=item.filename;m.file_name(name)
            mode=item.external_attr>>16
            if item.is_dir() or stat.S_IFMT(mode) not in (0,stat.S_IFREG):
                raise ValueError('unsafe_archive_member')
            dest=target_path(row,candidate,name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            digest=hashlib.sha256()
            with z.open(item) as source, dest.open('xb') as out:
                for chunk in iter(lambda:source.read(65536),b''):
                    guard();digest.update(chunk);out.write(chunk)
            if digest.hexdigest()!=index[name]:raise ValueError('file_checksum_mismatch')


def target_path(row,candidate,name):
    return candidate/name if row['id']=='x4.core' else candidate/row['root']/name


def reuse(row, inventory, candidate, guard):
    # Copy, never hardlink. Do not allow live edits after verification to enter the candidate.
    for name,value in row['files'].items():
        guard()
        source=inventory.source(row,name,guard)
        if source is None or source.is_symlink() or not source.is_file():
            raise ValueError('local_component_changed')
        dest=target_path(row,candidate,name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        checksum=hashlib.sha256()
        with source.open('rb') as src,dest.open('xb') as out:
            for chunk in iter(lambda:src.read(65536),b''):
                guard();checksum.update(chunk);out.write(chunk)
        if checksum.hexdigest()!=value:raise ValueError('local_component_changed')


def assemble(catalog,inventory,destination,online,guard,download=fetch_package,report=lambda *args:None,download_dir=None,cached_ids=()):
    """Stage all packages, verify per-file hashes, and expose only a complete factory candidate.

    Applying to live state and preserving user data are separate transaction stages.
    A failure or print-state change removes the temporary candidate and archives.
    """
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():raise FileExistsError(str(destination))
    if inventory.exists and (destination.resolve()==inventory.root or inventory.app in destination.resolve().parents):
        raise ValueError('candidate_inside_application')
    check_now(guard);require_online(online)
    rows=m.validate(catalog)
    tasks=plan(catalog,inventory,guard)
    if any(t['state']=='newer' for t in tasks):raise ValueError('newer_component_present')
    required=sum(t['size'] for t in tasks if t['download'])
    # Reserve room for temporary archives, staged files and recovery. The apply layer checks again.
    if shutil.disk_usage(str(destination.parent)).free < required+sum(row['unpacked_size'] for row in rows.values())+8*1024*1024:
        raise OSError('insufficient_free_space')
    archives=Path(download_dir) if download_dir is not None else destination.parent
    if archives.resolve()!=archives or not archives.is_dir():raise ValueError('unsafe_download_area')
    with tempfile.TemporaryDirectory(dir=str(archives),prefix='.online-packages-') as downloads, \
            tempfile.TemporaryDirectory(dir=str(destination.parent),prefix='.online-update-') as tmp:
        work=Path(tmp);candidate=work/'candidate';candidate.mkdir()
        for task in tasks:
            if task['state']=='withdrawn':continue
            check_now(guard);require_online(online)
            row=rows[task['id']]
            cached = task['id'] in cached_ids
            report('download' if task['download'] and not cached else 'reuse',task['id'])
            if task['download']:
                zip_path=Path(downloads)/'component.zip'
                download(row,zip_path,online,guard)
                if not cached:report('verify',task['id'])
                extract(row,zip_path,candidate,guard)
                zip_path.unlink()
            else:
                reuse(row,inventory,candidate,guard)
        for name in ('data','backups','temp','logs','trash'):
            (candidate/name).mkdir()
        for row in rows.values():
            if row['id'].startswith('x4.extension.'):
                (candidate/row['root']/'data').mkdir()
        seed=candidate/'core/online_manager_cards_seed.json'
        if not seed.is_file():raise ValueError('missing_factory_seed')
        shutil.copyfile(str(seed),str(candidate/'manager-cards.json'))
        (candidate/'.server-mode').write_text('offline')
        # Independent final verification guards against writes, bad archives or an incomplete candidate.
        for row in rows.values():
            for name,value in row['files'].items():
                guard()
                if file_hash(target_path(row,candidate,name))!=value:raise ValueError('candidate_checksum_mismatch')
        check_now(guard);require_online(online)
        candidate.rename(destination)
    return tasks
