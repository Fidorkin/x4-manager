"""Bootstrap the independent installer without importing the installed Manager.

The development entry point supports read-only checks and verified preparation.
Activation is deliberately not exposed until transactional migration is integrated.
"""
import argparse
import json
from pathlib import Path
import os
import shutil
import sys
import tempfile
import subprocess

from installer.check_print_state import require_idle, PrintMonitor
from . import manifest as m
from .candidate import extract, reuse
from .local_inventory import Inventory, plan, safe_path
from .transport import fetch_catalog, fetch_package, require_online, check_now
from .operation_state import exclusive, State

WORKSPACE=Path('/home/mks/x4-manager')


def server_online(root):
    """Honor the installed OFFLINE flag without importing Manager code."""
    if not root.exists():return True
    if root.is_symlink() or root.resolve()!=root:return False
    app=root/'app'
    if not app.exists():return not any(root.iterdir())
    try:
        if not safe_path(root,'updater').is_dir():return False
        mode=safe_path(root,'updater/.server-mode')
        if not mode.exists():return True
        return mode.is_file() and mode.stat().st_size<=64 and mode.read_text().strip()=='online'
    except (OSError,ValueError):return False


def load_installer(catalog, inventory, work, online, guard, download=fetch_package):
    """Fetch only if absent, old, or damaged. Snapshot current files before import."""
    row=m.validate(catalog)['x4.installer']
    local=inventory.versions.get('x4.installer')
    if local is not None and m.version_key(local)>m.version_key(row['version']):
        raise ValueError('newer_installer_present')
    target=work/'verified';target.mkdir()
    seed=None
    check_now(guard);require_online(online)
    if inventory.matches(row,guard):
        reuse(row,inventory,target,guard)
    else:
        seed=work/'installer.zip'
        download(row,seed,online,guard)
        extract(row,seed,target,guard)
    check_now(guard)
    return target,seed


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','prepare'],default='check',nargs='?')
    parser.add_argument('--destination',type=Path,help='A new staging directory for prepare')
    args=parser.parse_args(argv)
    if os.geteuid()==0 or Path.home()!=WORKSPACE.parent:
        parser.error('Run as mks, not root')
    if args.action=='prepare' and args.destination is None:parser.error('prepare needs --destination')
    root=WORKSPACE;online=lambda:server_online(root)
    with exclusive(root):
        require_online(online)
        catalog=fetch_catalog(online)
        inventory=Inventory(root)
        report=plan(catalog,inventory)
        if inventory.exists:
            State(root).checked(report,catalog['release'])
        if args.action=='check':
            print(json.dumps(dict(release=catalog['release'],components=report),ensure_ascii=False));return 0
        require_idle()
        guard=PrintMonitor()
        base=root/'download' if inventory.exists else root.parent
        if base.is_symlink() or not base.is_dir() or base.resolve()!=base:
            raise ValueError('unsafe_staging_area')
        destination=args.destination.absolute()
        if destination.parent!=base or destination.exists() or destination.is_symlink():
            raise ValueError('destination_outside_staging_area')
        with tempfile.TemporaryDirectory(dir=str(base),prefix='.installer-bootstrap-') as name:
            work=Path(name)
            verified,seed=load_installer(catalog,inventory,work,online,guard)
            metadata=work/'catalog.json';metadata.write_text(json.dumps(catalog))
            # The installer snapshot, not Manager's import path, supplies the engine.
            subprocess.run([sys.executable,'-I','-B','-c',
                'import sys; sys.path.insert(0,sys.argv.pop(1)); from installer.online_update.prepare_entry import main; main()',
                str(verified),str(root),str(metadata),str(destination),str(seed or '')],check=True,cwd=str(work))
        print('Verified candidate: '+str(destination));return 0


if __name__=='__main__':raise SystemExit(main())
