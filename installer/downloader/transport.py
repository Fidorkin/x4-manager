"""Bounded HTTPS transfer; check ONLINE and print state throughout artifact downloads."""
import hashlib
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

from installer.progress.events import emit, reporting, current_sink
from installer.verification.manifest import MAX_MANIFEST, artifact_name, parse

BASE_URL='https://raw.githubusercontent.com/Fidorkin/x4-manager/main/releases/'


class Offline(RuntimeError):
    pass


def require_online(online):
    if online() is not True:
        raise Offline('server_offline')


def check_now(guard):
    if guard:
        getattr(guard,'fresh',guard)()


def transfer(url, stream, limit, online, guard=None, timeout=180, popen=subprocess.Popen):
    """Use curl IPv4 (factory Linux), no redirects; poll state even on a stalled socket."""
    if not url.startswith(BASE_URL) or not url[len(BASE_URL):] or '..' in url[len(BASE_URL):].split('/'):
        raise ValueError('untrusted_download_source')
    require_online(online)
    check_now(guard)
    proc=popen(['/usr/bin/curl','-4','--fail','--silent','--show-error','--proto','=https',
                '--connect-timeout','8','--max-time',str(timeout),'--max-filesize',str(limit),url],
               stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,close_fds=True)
    count=0
    checksum=hashlib.sha256()
    deadline=time.monotonic()+timeout+2
    next_check=time.monotonic()+0.75
    next_report=0
    try:
        while True:
            now=time.monotonic()
            if now>=deadline:
                raise TimeoutError('download_timeout')
            require_online(online)
            if guard and now>=next_check:
                check_now(guard)
                next_check=time.monotonic()+0.75
            if guard and now>=next_report:
                emit("download_bytes",url.rsplit("/",1)[-1],count,limit)
                next_report=now+1
            if not select.select([proc.stdout],[],[],0.25)[0]:
                continue
            chunk=os.read(proc.stdout.fileno(),65536)
            if not chunk:
                break
            count+=len(chunk)
            if count>limit:
                raise ValueError('download_size_limit')
            stream.write(chunk)
            checksum.update(chunk)
        if proc.wait(timeout=3)!=0:
            raise OSError('download_failed')
        require_online(online)
        check_now(guard)
        if guard:emit("download_bytes",url.rsplit("/",1)[-1],count,limit)
        return count,checksum.hexdigest()
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()


def fetch_catalog(online, fetch=transfer):
    # Metadata is the only network operation allowed during printing.
    import io
    out=io.BytesIO()
    fetch(BASE_URL+'current_v2.json',out,MAX_MANIFEST,online,timeout=25)
    catalog=parse(out.getvalue())
    if catalog['schema']!=2:raise ValueError('unsupported_catalog')
    return catalog


def fetch_package(row, destination, online, guard, fetch=transfer):
    """Expose a file only after exact length, SHA-256 and final safety checks."""
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(str(destination))
    name=artifact_name(row['id'],row['version'],row['sha256'])
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=str(destination.parent),prefix='.partial-',delete=False) as out:
            tmp=Path(out.name)
            sink=current_sink()
            if sink is None:
                size,sha=fetch(BASE_URL+'packages/'+name,out,row['size'],online,guard)
            else:
                with reporting(lambda phase,component,done,total:sink(phase,row['id'],done,total)):
                    size,sha=fetch(BASE_URL+'packages/'+name,out,row['size'],online,guard)
            if size!=row['size'] or sha!=row['sha256']:
                raise ValueError('package_checksum_mismatch')
            out.flush()
            os.fsync(out.fileno())
        check_now(guard)
        require_online(online)
        # link fails rather than overwriting an unexpected destination.
        os.link(str(tmp),str(destination))
    finally:
        if tmp is not None:
            tmp.unlink()
    return destination
