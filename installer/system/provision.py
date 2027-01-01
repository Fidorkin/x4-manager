"""Privileged portion of a verified fresh kit. No imports from the installed app."""
import hashlib
from http.client import HTTPConnection, HTTPException
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import time

# The builder embeds the exact unit and helper checked in the distribution.
SERVICE_TEXT = None
HELPER_TEXT = None
PORT_MIGRATION_SOURCE = None
EMMC_PERMISSION = False


def service_ready(host,version,port=8888):
    for _ in range(12):
        conn=HTTPConnection(host,port,timeout=2)
        try:
            for path,marker in (('/api/system',None),('/',b'id="app-shell"'),('/app.js',b'X4PublishedLayout'),('/app.css',b'.card')):
                conn.request('GET',path)
                response=conn.getresponse()
                data=response.read(2097153)
                if response.status!=200 or not data or len(data)>2097152:
                    raise ValueError('HTTP response')
                if marker is not None:
                    if marker not in data:
                        raise ValueError('Interface incomplete')
                else:
                    info=json.loads(data)
                    if info.get('manager_id')!='x4-manager' or info.get('installer_version')!=version:
                        raise ValueError('Unexpected server')
            return
        except (HTTPException,OSError,ValueError,AttributeError):
            time.sleep(1)
        finally:
            conn.close()
    raise RuntimeError('No healthy Manager on the expected port')


def check_system(u):
    for path in (u.SERVICE,u.SUDOERS,Path(u.HELPER),
                 u.SERVICE.parent/'multi-user.target.wants'/u.UNIT):
        if path.exists() or path.is_symlink():
            raise FileExistsError(str(path))
    if u.RULE.parent.exists() or u.RULE.parent.is_symlink():
        import stat
        directory=u.RULE.parent
        info=directory.lstat()
        if (directory.resolve()!=directory or not stat.S_ISDIR(info.st_mode)
                or info.st_uid!=0 or info.st_mode&0o077):
            raise FileExistsError(str(directory))
        # The unprivileged preflight cannot list root-private backups.
        # The privileged install repeats this check before writing anything.
        if os.geteuid()==0 and not u.validate_retained_backups():
            raise FileExistsError(str(directory))
    state=u.run('systemctl','show','-p','LoadState','--value',u.UNIT,
                stdout=subprocess.PIPE,text=True,timeout=10).stdout.strip()
    if state!='not-found':
        raise RuntimeError('Manager service already exists')
    listeners=u.run('ss','-H','-ltn','sport = :8888',stdout=subprocess.PIPE,text=True,timeout=5).stdout
    if listeners.strip():
        raise RuntimeError('Port 8888 already in use')
    if hashlib.sha256(SERVICE_TEXT.encode()).hexdigest()!=u.SERVICE_HASH:
        raise ValueError('Unexpected service content')
    u.idle()


def sudo_policy(u,emmc=False,expansion_check=True,expansion_write=None,policy_check=None,rdp=True,rdp_packages=True,rdp_repositories=True,capacity=True,emmc_tools=True):
    commands=[u.HELPER+' uninstall '+str(n) for n in range(1,8)]
    if emmc:
        # Exact argument string; no wildcards, arbitrary paths or shells.
        commands.append(u.HELPER+' emmc-cleanup')
    if policy_check is None:
        policy_check=emmc
    if policy_check:
        commands.append(u.HELPER+' emmc-policy-check')
    if expansion_check:
        commands.append(u.HELPER+' emmc-expansion-check')
    if expansion_write is None:
        expansion_write=expansion_check
    if expansion_write:
        commands.append(u.HELPER+' emmc-expand')
    if capacity:
        commands.append(u.HELPER+' emmc-capacity')
    if emmc_tools:
        commands.extend(u.HELPER+' '+name for name in ('emmc-health','emmc-cache-policy'))
    if rdp:
        commands.append(u.HELPER+' rdp-log-fix')
        if rdp_packages:
            commands.extend(u.HELPER+' '+name for name in ('rdp-install','rdp-remove'))
            if rdp_repositories:
                commands.append(u.HELPER+' rdp-repositories')
    return ('mks ALL=(root) NOPASSWD: '+', '.join(commands)+'\n').encode()


def install_system(u,host,version):
    check_system(u)
    written={}
    started=False
    def create(path,body,mode):
        fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,mode)
        with os.fdopen(fd,'wb') as stream:
            written[path]=os.fstat(fd).st_ino
            stream.write(body.encode())
            stream.flush()
            os.fchmod(fd,mode)
            os.fsync(fd)
    try:
        create(u.SERVICE,SERVICE_TEXT,0o644)
        create(Path(u.HELPER),HELPER_TEXT,0o755)
        policy=sudo_policy(u,EMMC_PERMISSION).decode()
        u.run('/usr/sbin/visudo','-cf','-',input=policy,text=True)
        create(u.SUDOERS,policy,0o440)
        u.run('systemctl','daemon-reload')
        started=True
        u.run('systemctl','enable','--now',u.UNIT)
        service_ready(host,version)
        u.firewall()
        u.record()
        u.verify()
        u.system_links.create(u.ROOT, u.link_targets(include_firewall=u.RULE.is_file()))
    except BaseException:
        failures=[]
        def attempt(fn,*args):
            try:
                fn(*args)
            except Exception as exc:
                failures.append(str(exc))
        if started:
            attempt(u.run,'systemctl','disable','--now',u.UNIT)
            attempt(u.remove_firewall)
        if not failures:
            for path,inode in reversed(list(written.items())):
                if path.is_symlink() or path.lstat().st_ino!=inode:
                    failures.append('Replaced during install: '+str(path))
                else:
                    attempt(path.unlink)
            attempt(u.run,'systemctl','daemon-reload')
            if u.LEDGER.is_file():
                attempt(u.LEDGER.unlink)
            if u.RULE.parent.is_dir() and not any(u.RULE.parent.iterdir()):
                attempt(u.RULE.parent.rmdir)
        if failures:
            raise RuntimeError('Manual recovery required: '+', '.join(failures))
        raise



def durable_write(path, data, mode):
    import tempfile
    with tempfile.NamedTemporaryFile(dir=str(path.parent),delete=False) as out:
        tmp=Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(),mode)
            os.fsync(out.fileno())
            os.replace(str(tmp),str(path))
        finally:
            if tmp.exists():
                tmp.unlink()
    sync_parent(path)


def sync_parent(path):
    fd=os.open(str(path.parent),os.O_DIRECTORY|os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def trusted(path,owner):
    import stat
    info=path.lstat()
    if (path.resolve()!=path or not stat.S_ISREG(info.st_mode) or info.st_uid!=owner
            or info.st_mode&0o022 or info.st_nlink!=1):
        raise ValueError('Unsafe integration file: '+str(path))
    return path.read_bytes()


def upgrade_helper(u,check=False,owner=0):
    """Run from the standalone provisioner while activate holds the workspace lock."""
    import base64
    directory=u.LEDGER.parent
    info=directory.lstat()
    if (directory.resolve()!=directory or not directory.is_dir() or info.st_uid!=owner
            or info.st_mode&0o077):
        raise ValueError('Unsafe integration directory')
    helper=Path(u.HELPER)
    journal=directory/'helper_upgrade.json'
    for path in (u.SERVICE,u.SUDOERS,helper,u.LEDGER):
        trusted(path,owner)
    if u.RULE.exists() or u.RULE.is_symlink():
        trusted(u.RULE,owner)
    if u.digest(u.SERVICE) not in (u.SERVICE_HASH,getattr(u,"LEGACY_SERVICE_HASH",None)):
        raise ValueError('Unknown Manager unit')
    def rollback():
        saved=json.loads(trusted(journal,owner))
        original=base64.b64decode(saved['helper'],validate=True)
        receipt=base64.b64decode(saved['ledger'],validate=True)
        old=json.loads(receipt)
        # Journals from older releases did not touch sudoers. Recover either
        # form, but reject unknown manual changes rather than overwrite them.
        policy=(base64.b64decode(saved['sudoers'],validate=True)
                if 'sudoers' in saved else trusted(u.SUDOERS,owner))
        policy_hash=hashlib.sha256(policy).hexdigest()
        if (hashlib.sha256(original).hexdigest()!=old[str(helper)]
                or policy_hash!=old[str(u.SUDOERS)]
                or u.digest(helper) not in (old[str(helper)],saved['candidate'])
                or u.digest(u.SUDOERS) not in (policy_hash,saved.get('next_sudoers',policy_hash))
                or u.digest(u.LEDGER) not in (hashlib.sha256(receipt).hexdigest(),saved['next_ledger'])
                or u.digest(u.SERVICE)!=old[str(u.SERVICE)]
                or (json.loads(u.RULE.read_text()) if u.RULE.exists() else None)!=old['firewall']):
            raise ValueError('Integration changed during helper recovery')
        # Restore permission before helper; verification blocks mismatched
        # intermediate states. Do not write old-format unchanged sudoers.
        if u.digest(u.SUDOERS)!=policy_hash:
            durable_write(u.SUDOERS,policy,0o440)
        durable_write(helper,original,saved['mode'])
        durable_write(u.LEDGER,receipt,0o600)
        u.verify()
        journal.unlink()
        sync_parent(journal)
    if journal.exists() or journal.is_symlink():
        if check:
            raise RuntimeError('Pending helper upgrade. Retry --upgrade-layout')
        u.idle()
        rollback()
    u.verify()
    body=HELPER_TEXT.encode()
    digest=hashlib.sha256(body).hexdigest()
    old_policy=trusted(u.SUDOERS,owner)
    policy=sudo_policy(u,EMMC_PERMISSION)
    # Only exact Manager-generated current and legacy policies may be replaced.
    # Older owned policies are left untouched when no new permission is needed.
    if old_policy not in tuple(sudo_policy(u,cleanup,check_expansion,write_expansion,check_policy,rdp,rdp_packages,rdp_repositories,capacity,emmc_tools)
                               for emmc_tools in (False,True)
                               for capacity in (False,True)
                               for rdp_repositories in (False,True)
                               for rdp_packages in (False,True)
                               for rdp in (False,True)
                               for cleanup in (False,True) for check_expansion in (False,True)
                               for write_expansion in (False,True) for check_policy in (False,True)):
        if EMMC_PERMISSION:
            raise ValueError('Unrecognized Manager sudoers policy')
        policy=old_policy
    if check or (u.digest(helper)==digest and policy==old_policy):
        return
    if policy!=old_policy:
        u.run('/usr/sbin/visudo','-cf','-',input=policy.decode(),text=True)
    u.idle()
    old=trusted(helper,owner)
    ledger=trusted(u.LEDGER,owner)
    receipt=json.loads(ledger)
    receipt[str(helper)]=digest
    policy_hash=hashlib.sha256(policy).hexdigest()
    receipt[str(u.SUDOERS)]=policy_hash
    new=json.dumps(receipt).encode()
    saved=dict(helper=base64.b64encode(old).decode(),ledger=base64.b64encode(ledger).decode(),
               sudoers=base64.b64encode(old_policy).decode(),next_sudoers=policy_hash,
               candidate=digest,mode=helper.stat().st_mode&0o777,
               next_ledger=hashlib.sha256(new).hexdigest())
    durable_write(journal,json.dumps(saved).encode(),0o600)
    try:
        u.verify()
        durable_write(helper,body,0o755)
        if policy!=old_policy:
            durable_write(u.SUDOERS,policy,0o440)
        durable_write(u.LEDGER,new,0o600)
        u.verify()
    except BaseException:
        rollback()
        raise
    journal.unlink()
    sync_parent(journal)


def main():
    if not HELPER_TEXT or (sys.argv[1:]!=['check'] and (os.geteuid()!=0 or os.environ.get('SUDO_USER')!='mks')):
        raise SystemExit('Run installer/clean.py as mks')
    os.environ['PATH']='/usr/sbin:/usr/bin:/sbin:/bin'
    import types
    u=types.ModuleType('x4_maintenance')
    exec(compile(HELPER_TEXT,'maintenance','exec'),u.__dict__)
    if sys.argv[1:] in (['check-helper'],['upgrade-helper']):
        migration=types.ModuleType('x4_port_migration')
        exec(compile(PORT_MIGRATION_SOURCE,'port_migration.py','exec'),migration.__dict__)
        p=sys.modules[__name__]
        journal=u.LEDGER.parent/migration.JOURNAL
        if journal.exists() or journal.is_symlink():
            if sys.argv[1]=='check-helper':
                return  # The immediately following privileged retry recovers.
            migration.recover(u,p)
        upgrade_helper(u,check=sys.argv[1]=='check-helper')
        if sys.argv[1]=='check-helper':
            migration.preflight(u,p)
        else:
            migration.migrate(u,p)
        return
    if sys.argv[1:]==['check']:
        check_system(u)
        return
    if len(sys.argv)!=4 or sys.argv[1]!='install':
        raise SystemExit(2)
    host=ipaddress.IPv4Address(sys.argv[2])
    if not any(host in ipaddress.ip_network(cidr) for cidr in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('Expected a private IPv4 address')
    addresses=u.run('ip','-o','-4','addr','show','scope','global',stdout=subprocess.PIPE,text=True).stdout
    if not any(line.split()[3].split('/')[0]==str(host) for line in addresses.splitlines()):
        raise ValueError('Not a local interface')
    install_system(u,str(host),sys.argv[3])


if __name__=='__main__':
    main()
