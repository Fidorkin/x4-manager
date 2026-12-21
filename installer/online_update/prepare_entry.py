"""Execute only the verified installer snapshot selected by the bootstrap/worker."""
from pathlib import Path
import shutil
import sys

from installer.check_print_state import require_idle, PrintMonitor, PrintBlocked
from .bootstrap_entry import server_online
from . import manifest as m
from .candidate import assemble
from .local_inventory import Inventory
from .transport import fetch_package, require_online, Offline
from .operation_state import State
from .activation import activate
from .service_control import Service


def main():
    root,metadata,destination=(Path(arg) for arg in sys.argv[1:4])
    seed=Path(sys.argv[4]) if sys.argv[4] else None
    action=sys.argv[5] if len(sys.argv)>5 else 'prepare'
    if action not in ('prepare','update','repair'):raise ValueError('invalid_action')
    catalog=m.parse(metadata.read_bytes());inventory=Inventory(root)
    online=lambda:server_online(root)
    monitor=PrintMonitor();state=State(root) if inventory.exists else None
    def guard(force=False):
        require_online(online);monitor(force=force)
    guard.fresh=lambda:guard(True)
    def download(row,path,online,guard):
        if row['id']=='x4.installer' and seed:
            guard(force=True);shutil.copyfile(str(seed),str(path));return path
        return fetch_package(row,path,online,guard)
    def progress(phase,component=None):
        if state:state.update(action,phase,component)
    try:
        guard.fresh()
        assemble(catalog,inventory,destination,online,guard,download,progress)
        progress('prepared')
        if action!='prepare':
            if not inventory.exists:raise ValueError('existing_installation_required')
            activate(root,destination,catalog,Service(guard),online,guard,progress)
    except BaseException as error:
        if state:
            code=str(error) if isinstance(error,(PrintBlocked,Offline)) else type(error).__name__
            state.update(action,'blocked' if isinstance(error,(PrintBlocked,Offline)) else 'failed',error=code)
        raise
