"""Opt-in prevention of APT's two regenerable binary index files."""
import os
from pathlib import Path
import re
import secrets
import subprocess

from emmc.cleanup.emmc_executor import apt_locks, directory, trusted, CleanupError

PARTS=('etc','apt','apt.conf.d')
NAME='99-x4-manager-no-binary-cache'
CONTENT=b'// Managed by X4 Manager. Remove through eMMC Cleanup.\nDir::Cache::pkgcache "";\nDir::Cache::srcpkgcache "";\n'


def config_dump():
    try:
        proc=subprocess.run(['/usr/bin/apt-config','dump'],cwd='/',stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                            env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},timeout=5)
        if proc.returncode==0 and len(proc.stdout)<=262144:
            return proc.stdout.decode('utf-8')
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    return None


def effective(dump):
    if dump is None:
        return None
    vals=[re.findall(r'(?m)^Dir::Cache::'+key+r' "([^"\n]*)";$',dump)
          for key in ('pkgcache','srcpkgcache')]
    if not all(len(v)==1 for v in vals):
        return None
    return all(v[0]=='' for v in vals)


def owned(fd,dev,owner):
    try:
        entry=os.open(NAME,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    except FileNotFoundError:
        return 'absent'
    except OSError:
        return 'conflict'
    with os.fdopen(entry,'rb') as src:
        info=os.fstat(src.fileno())
        if not trusted(info,owner,dev) or info.st_size!=len(CONTENT) or src.read(len(CONTENT)+1)!=CONTENT:
            return 'conflict'
        return 'managed'


def status(root=Path('/'),owner=0,reader=config_dump):
    try:
        with directory(root,PARTS,owner) as (fd,dev):
            managed=owned(fd,dev,owner)
    except (OSError,CleanupError):
        managed='unavailable'
    return dict(managed=managed,disabled=effective(reader()))


def change(enabled,idle,root=Path('/'),owner=0,reader=config_dump):
    if type(enabled) is not bool:
        raise CleanupError('invalid_cache_policy')
    idle()
    with apt_locks(root,owner),directory(root,PARTS,owner) as (fd,dev):
        old=owned(fd,dev,owner)
        if old=='conflict':
            raise CleanupError('cache_config_conflict')
        idle()
        if enabled and old=='absent':
            # Write a complete fsynced file, then publish without overwriting an
            # existing entry. A power cut cannot expose an incomplete APT config.
            temp='.x4-cache-'+secrets.token_hex(8)
            entry=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644,dir_fd=fd)
            published=False
            try:
                with os.fdopen(entry,'wb') as out:
                    out.write(CONTENT);out.flush();os.fsync(out.fileno())
                os.link(temp,NAME,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
                published=True
                os.unlink(temp,dir_fd=fd)
                os.fsync(fd)
                if effective(reader()) is not True:
                    raise CleanupError('cache_config_not_effective')
            except BaseException:
                if published and owned(fd,dev,owner)=='managed':
                    os.unlink(NAME,dir_fd=fd)
                raise
            finally:
                try:os.unlink(temp,dir_fd=fd)
                except FileNotFoundError:pass
                os.fsync(fd)
        elif not enabled and old=='managed':
            os.unlink(NAME,dir_fd=fd);os.fsync(fd)
    return status(root,owner,reader)


def restore_owned(idle,root=Path('/'),owner=0):
    """Uninstall: revert our exact file only; never remove a foreign config."""
    try:
        with directory(root,PARTS,owner) as (fd,dev):
            if owned(fd,dev,owner)!='managed':
                return
    except FileNotFoundError:
        return
    change(False,idle,root,owner)
