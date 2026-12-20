"""Execute only the verified installer snapshot selected by the bootstrap."""
from pathlib import Path
import shutil
import sys

from installer.check_print_state import require_idle, PrintMonitor
from .bootstrap_entry import server_online
from . import manifest as m
from .candidate import assemble
from .local_inventory import Inventory
from .transport import fetch_package
from .operation_state import State


def main():
    root,metadata,destination=(Path(arg) for arg in sys.argv[1:4])
    seed=Path(sys.argv[4]) if sys.argv[4] else None
    catalog=m.parse(metadata.read_bytes());inventory=Inventory(root)
    online=lambda:server_online(root)
    require_idle();guard=PrintMonitor();state=State(root) if inventory.exists else None
    def download(row,path,online,guard):
        if row['id']=='x4.installer' and seed:
            guard(force=True);shutil.copyfile(str(seed),str(path));return path
        return fetch_package(row,path,online,guard)
    def progress(phase,component):
        if state:state.update('prepare',phase,component)
    try:
        assemble(catalog,inventory,destination,online,guard,download,progress)
        if state:state.update('prepare','prepared')
    except BaseException as error:
        if state:state.update('prepare','failed',error=type(error).__name__)
        raise
