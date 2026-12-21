"""Reproducible zipapp embedded in the installed, root-owned maintenance helper."""
import io
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[2]
SOURCES=('check_print_state.py','online_update/__init__.py','online_update/manifest.py',
         'online_update/transport.py','online_update/overrides.py','online_update/local_inventory.py',
         'online_update/candidate.py','online_update/operation_state.py','online_update/bootstrap_entry.py',
         'online_update/fs_ops.py','online_update/preserve.py','online_update/activation.py',
         'online_update/service_control.py','online_update/worker.py')


def archive():
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as out:
        def add(name,raw):
            entry=zipfile.ZipInfo(name);entry.external_attr=0o100644<<16
            out.writestr(entry,raw,compress_type=zipfile.ZIP_DEFLATED)
        add('__main__.py',b'from installer.online_update.worker import main\nmain()\n')
        add('installer/__init__.py',b'')
        for name in SOURCES:add('installer/'+name,(ROOT/'installer'/name).read_bytes())
    return stream.getvalue()
