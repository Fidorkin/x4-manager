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


def service_ready(host,version):
    for _ in range(12):
        conn=HTTPConnection(host,8088,timeout=2)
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
    for path in (u.SERVICE,u.SUDOERS,Path(u.HELPER),u.RULE.parent,
                 u.SERVICE.parent/'multi-user.target.wants'/u.UNIT):
        if path.exists() or path.is_symlink():
            raise FileExistsError(str(path))
    state=u.run('systemctl','show','-p','LoadState','--value',u.UNIT,
                stdout=subprocess.PIPE,text=True,timeout=10).stdout.strip()
    if state!='not-found':
        raise RuntimeError('Manager service already exists')
    listeners=u.run('ss','-H','-ltn','sport = :8088',stdout=subprocess.PIPE,text=True,timeout=5).stdout
    if listeners.strip():
        raise RuntimeError('Port 8088 already in use')
    if hashlib.sha256(SERVICE_TEXT.encode()).hexdigest()!=u.SERVICE_HASH:
        raise ValueError('Unexpected service content')
    u.idle()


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
        commands=[u.HELPER+' uninstall '+str(n) for n in range(1,8)]
        policy='mks ALL=(root) NOPASSWD: '+', '.join(commands)+'\n'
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


def main():
    if not HELPER_TEXT or (sys.argv[1:]!=['check'] and (os.geteuid()!=0 or os.environ.get('SUDO_USER')!='mks')):
        raise SystemExit('Run installer/clean.py as mks')
    os.environ['PATH']='/usr/sbin:/usr/bin:/sbin:/bin'
    import types
    u=types.ModuleType('x4_maintenance')
    exec(compile(HELPER_TEXT,'maintenance','exec'),u.__dict__)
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
