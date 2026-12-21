"""Conservative Debian 10 archive migration for the RDP maintenance card."""
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import subprocess
from emmc.cleanup.emmc_cleanup import debian_version

APT = Path('/etc/apt')
BACKUPS = Path('/var/lib/x4-manager-local/rdp-apt-backups')
OLD = {'deb.debian.org/debian': ('debian', {'buster','buster-updates','buster-backports'}),
       'security.debian.org': ('debian-security', {'buster/updates'}),
       'security.debian.org/debian-security': ('debian-security', {'buster/updates'}),
       'deb.debian.org/debian-security': ('debian-security', {'buster/updates'})}
ARCHIVES = {'archive.debian.org/debian': {'buster','buster-updates','buster-backports'},
            'archive.debian.org/debian-security': {'buster/updates'}}
LINE = re.compile(r'^(\s*deb(?:-src)?\s+)(\[[^\]\n]+\]\s+)?(https?://[^\s]+)(\s+)([^\s#]+)([^\n]*)(\n?)$')
ENV = {'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C','HOME':'/root','DEBIAN_FRONTEND':'noninteractive'}


def trusted(path, directory=False, owner=0, armbian_read_only=False):
    info=path.lstat()
    # Known factory exception: root:root 0664 armbian.list is only read to
    # establish that it is unrelated. It is never included in the repair plan.
    group_write_allowed = (armbian_read_only and not directory and
                           info.st_gid==owner and stat.S_IMODE(info.st_mode)==0o664)
    if (path.resolve()!=path or info.st_uid!=owner or (info.st_mode&0o022 and not group_write_allowed)
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (not directory and (info.st_nlink!=1 or info.st_size>262144))):
        raise ValueError('Unsafe APT configuration')
    return info


def transform(source):
    changed=False
    archive=[]
    output=[]
    for line in source.splitlines(keepends=True):
        m=LINE.fullmatch(line)
        if not m:
            # Unknown formats mentioning the factory endpoints are not rewritten.
            if line.lstrip().startswith(('deb ','deb-src ')) and 'buster' in line and any(host in line for host in OLD):
                raise ValueError('Unsupported Buster entry')
            output.append(line)
            continue
        lead,options,url,sep,suite,rest,end=m.groups()
        host=url.split('://',1)[1].rstrip('/')
        old=OLD.get(host)
        if old and suite in old[1]:
            # Preserve supported architecture and keyring options only; never
            # inherit trusted=yes or options weakening authentication.
            if options and any(not re.fullmatch(r'(?:arch(?:[+-])?=[a-z0-9,]+|signed-by=/usr/share/keyrings/debian-archive-keyring\.gpg|check-valid-until=yes)',v)
                               for v in options.strip()[1:-1].split()):
                raise ValueError('Unsupported Buster source options')
            host='archive.debian.org/'+old[0]
            url='https://'+host
            line=lead+(options or '')+url+sep+suite+rest+end
            changed=True
        if host in ARCHIVES and suite in ARCHIVES[host]:
            if options and any(not re.fullmatch(r'(?:arch(?:[+-])?=[a-z0-9,]+|signed-by=/usr/share/keyrings/debian-archive-keyring\.gpg|check-valid-until=yes)',v)
                               for v in options.strip()[1:-1].split()):
                raise ValueError('Unsupported archive source options')
            archive.append((lead+(options or '')+'https://'+host+sep+suite+rest).strip())
        output.append(line)
    return ''.join(output),changed,archive


def plan(root=APT, owner=0):
    trusted(root,True,owner)
    parts=root/'sources.list.d'
    files=[]
    main=root/'sources.list'
    if main.exists() or main.is_symlink(): files.append(main)
    if parts.exists() or parts.is_symlink():
        trusted(parts,True,owner)
        for file in sorted(parts.iterdir()):
            if file.suffix in ('.list','.sources') and re.fullmatch(r'[A-Za-z0-9_.-]+',file.name):
                files.append(file)
    changes={}; entries=[]
    for file in files:
        factory_armbian=file==parts/'armbian.list'
        info=trusted(file,False,owner,armbian_read_only=factory_armbian)
        raw=file.read_bytes()
        source=raw.decode('utf-8')
        if file.suffix=='.sources':
            if 'buster' in source and any(host in source for host in OLD):
                raise ValueError('Unsupported deb822 Buster configuration')
            continue
        updated,changed,archive=transform(source)
        if factory_armbian and info.st_mode&0o022:
            # Relaxed metadata is never sufficient for an entry we would
            # copy into privileged APT or write back, even for this filename.
            active=[line for line in source.splitlines() if not line.lstrip().startswith('#')]
            if changed or archive or any(host in line for line in active for host in tuple(OLD)+tuple(ARCHIVES)):
                raise ValueError('Unsafe Debian entry in writable Armbian source')
            continue
        entries.extend(archive)
        if changed:
            changes[file]=(raw,updated.encode('utf-8'),stat.S_IMODE(info.st_mode),info.st_gid)
    return changes,sorted(set(entries))


def status(version):
    if version!='10': return 'not_applicable'
    try:
        changes,entries=plan()
        return 'legacy' if changes else 'archive' if entries else 'other'
    except (OSError,ValueError,UnicodeError):
        return 'unsupported'


def atomic(path,data,mode,gid):
    fd,name=tempfile.mkstemp(prefix='.x4-rdp-',dir=str(path.parent))
    try:
        with os.fdopen(fd,'wb') as out:
            os.fchmod(out.fileno(),mode)
            os.fchown(out.fileno(),-1,gid)
            out.write(data);out.flush();os.fsync(out.fileno())
        os.replace(name,str(path))
        directory=os.open(str(path.parent),os.O_DIRECTORY|os.O_RDONLY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        if os.path.exists(name): os.unlink(name)


def run(args,timeout):
    result=subprocess.run(args,cwd='/',env=ENV,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          encoding='utf-8',errors='replace',timeout=timeout,check=True)
    if any(line.startswith(('W:','E:','Err:')) for line in result.stdout.splitlines()):
        raise RuntimeError('APT archive verification failed')
    return result.stdout


def refresh(entries,root,progress=None):
    # APT checks only the verified official archive sources, never rewrites or
    # updates third-party repositories. Keep other repositories' indices.
    with tempfile.TemporaryDirectory(prefix='.x4-rdp-',dir=str(root)) as tmp:
        folder=Path(tmp);folder.chmod(0o755)
        source=folder/'archive.list'
        source.write_text('\n'.join(entries)+'\n',encoding='utf-8')
        source.chmod(0o644)
        options=['-o','Dir::Etc::sourcelist='+str(source),'-o','Dir::Etc::sourceparts=-',
                 '-o','APT::Get::List-Cleanup=false','-o','Acquire::Retries=0',
                 '-o','Acquire::http::Timeout=15','-o','Acquire::https::Timeout=15',
                 '-o','Acquire::AllowInsecureRepositories=false',
                 '-o','Acquire::AllowDowngradeToInsecureRepositories=false',
                 '-o','APT::Get::AllowUnauthenticated=false',
                 '-o','Acquire::https::Verify-Peer=true','-o','Acquire::https::Verify-Host=true',
                 '-o','Acquire::Check-Date=true','-o','Acquire::Check-Valid-Until=true',
                 '-o','Dir::Cache::pkgcache=','-o','Dir::Cache::srcpkgcache=']
        if progress: progress('archive_download_verify')
        run(['/usr/bin/apt-get',*options,'update'],360)
        if progress: progress('archive_verify')
        policy=run(['/usr/bin/apt-cache',*options,'policy','xrdp','xorgxrdp'],30)
        candidates=re.findall(r'^\s*Candidate:\s*(\S+)',policy,re.M)
        if len(candidates)!=2 or '(none)' in candidates:
            raise RuntimeError('XRDP packages unavailable in archives')


def repair(idle,root=APT,backups=BACKUPS,owner=0,progress=None):
    if progress: progress("check")
    if debian_version()!='10': raise RuntimeError('Unsupported Debian release')
    idle()
    changes,entries=plan(root,owner)
    if not changes or not entries: raise RuntimeError('No supported retired sources')
    trusted(backups.parent,True,owner)
    backups.mkdir(mode=0o700,exist_ok=True)
    trusted(backups,True,owner)
    if progress: progress("backup")
    saved=Path(tempfile.mkdtemp(prefix='apt-',dir=str(backups)))
    # Durable original files and mapping remain even if the operation is interrupted.
    manifest=[]
    for i,(path,(old,new,mode,gid)) in enumerate(changes.items()):
        name=str(i)+'.list'
        atomic(saved/name,old,0o600,os.getgid())
        manifest.append(dict(path=str(path),backup=name,mode=mode,gid=gid))
    atomic(saved/'manifest.json',json.dumps(manifest).encode(),0o600,os.getgid())
    # No live source changes before signed metadata and package candidates are verified.
    if progress:
        refresh(entries,root,progress)
    else:
        refresh(entries,root)
    idle()
    if plan(root,owner)!=(changes,entries): raise RuntimeError('APT sources changed during verification')
    if progress: progress("switch_repositories")
    written=[]
    try:
        for path,(old,new,mode,gid) in changes.items():
            trusted(path,False,owner)
            if path.read_bytes()!=old: raise RuntimeError('APT source changed')
            written.append(path)
            atomic(path,new,mode,gid)
        if progress: progress("verify")
        if plan(root,owner)[0]: raise RuntimeError('Archive switch not verified')
    except BaseException:
        for path in reversed(written):
            old,new,mode,gid=changes[path]
            if path.read_bytes()==new: atomic(path,old,mode,gid)
        raise
