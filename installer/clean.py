"""Clean installation on a printer with no previously installed Manager."""
import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent),str(HERE)]
import activate as a
from installer.installation import place_runtime
import stage
import components as c
import portable as p


def check(root,source):
    stage.require_kit()
    staged=(source.parent==root/'temp' and source.name.startswith('candidate-') and source.resolve()==source)
    if root.resolve()!=root or root.is_symlink() or (root in source.resolve().parents and not staged):
        raise ValueError('Unpack the kit outside the target directory')
    if root.exists() and (not root.is_dir() or (any(root.iterdir()) and not (staged and all(p.name in ('download','temp') and p.is_dir() and not p.is_symlink() for p in root.iterdir()))) or root.stat().st_uid!=os.geteuid()
                          or root.stat().st_mode & 0o022):
        raise FileExistsError('Clean installation requires a missing or empty private workspace')
    if not (source/'manager-cards.json').is_file():
        raise ValueError('An unpacked development package is required')
    c.space(root.parent,sum(f.stat().st_size for f in c.files(source)))
    for file in ('printer_data/printer_data.py','printer_data/printer_stack.py','installer/recovery/printer_recovery.py',
                 'api/start_HTTP_server.py','api/http_server/routes.py','adapter/adapter_runtime.py',
                 'installer/legacy/legacy_context.py','installer/legacy/installer_decision.py',
                 'installer/legacy/compatibility.py','installer/legacy/manager_installer_cli.py',
                 'adapter/adapter_registry.py','core/runtime_paths.py','core/api_server.py','core/render_interface.py',
                 'core/web/app.js','core/web/index.html','core/web/app.css',
                 'core/identities.json','installer/system/provision.py','uninstaller/cleanup.py'):
        if not (source/file).is_file() or not (source/file).stat().st_size:
            raise ValueError('Missing file: '+file)
    c.idle()
    return p.read(p.release_file(source,'build_info.json'))['installer_version']


def privileged(*args):
    if args==('check',):
        subprocess.run(['/usr/bin/python3','-I','-B',str(HERE/'system/provision.py'),'check'],check=True,cwd='/')
        return
    source=(HERE/'system/provision.py').read_bytes()
    subprocess.run(['/usr/bin/sudo','-n','/usr/bin/python3','-I','-B','-',*args],
                   input=source,check=True,cwd='/')


def install(root,source,host,client,core_only=False):
    version=check(root,source)
    privileged('check')
    created=not root.exists()
    if created:
        root.mkdir(mode=0o700)
    app=root/'app'
    installed=None
    split=False
    try:
        stage.stage(app)
        installed=a.identity(app)
        place_runtime.split(app,create_download=not (root/'download').is_dir(),keep_temp=(root/'temp').is_dir())
        split=True
        # Kits are offline for local testing; a genuine fresh installation starts ONLINE.
        p.set_online(app,True)
        a.switch_runtime.validate(app)
        if core_only:
            for folder in p.movable_entries(app):
                shutil.rmtree(str(folder))
        p.write(p.state_file(app,'.uninstall-client'),{'address':str(ipaddress.IPv4Address(client))})
        c.idle()
        privileged('install',host,version)
    except BaseException:
        # Keep the application if privileged cleanup could not safely finish.
        unit=Path('/etc/systemd/system')/a.UNIT
        if installed and not unit.exists() and not unit.is_symlink() and a.identity(app)==installed:
            if split:
                place_runtime.join(app,keep_staging=not created)
            shutil.rmtree(str(app))
        if created and not any(root.iterdir()):
            root.rmdir()
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    args=parser.add_mutually_exclusive_group(required=True)
    args.add_argument('--check',action='store_true')
    args.add_argument('--install',action='store_true')
    parser.add_argument('--core-only',action='store_true',help='Only core pages, no optional modules')
    opt=parser.parse_args()
    if os.geteuid()==0 or pwd.getpwuid(os.geteuid()).pw_name!='mks':
        parser.error('Запустите от mks без sudo.')
    import home_install
    host=home_install._lan_address()
    if host=='127.0.0.1':
        parser.error('Нужен адрес принтера в локальной сети.')
    peer=os.environ.get('SSH_CONNECTION','').split()
    client=ipaddress.IPv4Address(peer[0] if peer else '127.0.0.1')
    root=a.WORKSPACE
    fd=os.open(str(root.parent),os.O_RDONLY|os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if opt.check:
            version=check(root,HERE.parent)
            privileged('check')
            print(json.dumps(dict(candidate=version,host=host,port=8088,client=str(client),core_only=opt.core_only)))
        else:
            install(root,HERE.parent,host,str(client),opt.core_only)
            print('X4 Manager http://{}:8088/'.format(host))
    finally:
        os.close(fd)
