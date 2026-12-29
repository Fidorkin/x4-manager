"""Execute only the verified installer snapshot selected by the bootstrap/worker."""
from contextlib import nullcontext
from pathlib import Path
import os
import shutil
import sys

from installer.printer_safety.check_print_state import require_idle, PrintMonitor, PrintBlocked
from installer.bootstrap.bootstrap_entry import server_online
from installer.verification import manifest as m
from installer.installation.candidate import assemble
from installer.verification.local_inventory import Inventory
from installer.downloader.transport import fetch_package, require_online, Offline
from installer.state.operation_state import State, atomic_json
from installer.verification.local_inventory import plan
from installer.installation.initial_install import provision
from installer.verification.helper_identity import matches
from installer.recovery.activation import activate
from installer.system.service_control import Service
from installer.backup.backup_rotation import rotate
from installer.progress.events import reporting
from installer.progress.terminal import Terminal
from installer.verification.maintenance_inventory import receipt, RECEIPT, report as maintenance_report


def main():
    root,metadata,destination=(Path(arg) for arg in sys.argv[1:4])
    seed=Path(sys.argv[4]) if sys.argv[4] else None
    action=sys.argv[5] if len(sys.argv)>5 else 'prepare'
    if action not in ('prepare','update','repair','install'):raise ValueError('invalid_action')
    catalog=m.parse(metadata.read_bytes());inventory=Inventory(root)
    online=lambda:server_online(root)
    monitor=PrintMonitor();state=State(root) if inventory.exists else None
    language=os.environ.get('X4_TERMINAL_LANGUAGE')
    terminal=Terminal(language) if action=='install' and language in ('en','ru') else None
    def guard(force=False):
        require_online(online);monitor(force=force)
        if terminal:terminal.heartbeat()
    guard.fresh=lambda:guard(True)
    def download(row,path,online,guard):
        if row['id']=='x4.installer' and seed:
            guard(force=True);shutil.copyfile(str(seed),str(path));return path
        return fetch_package(row,path,online,guard)
    def progress(phase,component=None,done=None,total=None):
        if state:state.update(action,phase,component,done,total)
        if terminal:terminal.report(phase,component,done,total)
    try:
        with (terminal.pulse() if terminal else nullcontext()):
            guard.fresh()
            with reporting(progress):
                assemble(catalog,inventory,destination,online,guard,download,progress,download_dir=root/'download',cached_ids={'x4.installer'} if seed else ())
            progress('prepared')
            if action=='install':
                # This action is only issued by the independent PuTTY bootstrap.
                # No privileged provisioning is exposed through API/worker actions.
                if not inventory.exists or not matches(destination/'uninstaller/cleanup.py'):
                    progress("provision")
                    provision(destination,root,catalog,inventory,guard)
                if inventory.exists:
                    guard.fresh()
                    slot=activate(root,destination,catalog,Service(guard),online,guard,progress)
                    try:rotate(slot,online,guard)
                    except (OSError,ValueError,TypeError,PrintBlocked,Offline):pass
                else:
                    state=State(root)
                if state:
                    try:
                        atomic_json(root/'app'/RECEIPT,receipt(catalog))
                        atomic_json(state.folder/'catalog.json',catalog)
                        state.checked(maintenance_report(root,catalog,verify=True,online=True),catalog['release'])
                        state.update(action,'completed')
                    except (OSError,ValueError,TypeError):print('Installation completed; status could not be saved.',file=sys.stderr)
            elif action!='prepare':
                if not inventory.exists:raise ValueError('existing_installation_required')
                if not matches(destination/'uninstaller/cleanup.py'):
                    raise ValueError('helper_upgrade_requires_putty')
                slot=activate(root,destination,catalog,Service(guard),online,guard,progress)
                try:rotate(slot,online,guard)
                except (OSError,ValueError,TypeError,PrintBlocked,Offline):pass
    except BaseException as error:
        if state:
            code=str(error) if isinstance(error,(PrintBlocked,Offline)) or isinstance(error,ValueError) and str(error)=='helper_upgrade_requires_putty' else type(error).__name__
            state.update(action,'blocked' if isinstance(error,(PrintBlocked,Offline)) else 'failed',error=code)
        raise

    finally:
        if terminal:terminal.handoff()
