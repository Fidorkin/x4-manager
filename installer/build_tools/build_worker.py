"""Reproducible zipapp embedded in the installed, root-owned maintenance helper."""
import io
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[2]
SOURCES=('printer_safety/check_print_state.py','verification/manifest.py','verification/helper_identity.py',
         'downloader/transport.py','migration/overrides.py','verification/local_inventory.py',
         'installation/candidate.py','state/operation_state.py','progress/events.py','progress/terminal.py','progress/status.py',
         'progress/languages/en.json','progress/languages/ru.json','system/service_control.py','bootstrap/bootstrap_entry.py',
         'recovery/fs_ops.py','migration/preserve.py','recovery/activation.py',
         'verification/maintenance_inventory.py','update/selection.py','update/selected_activation.py','update/worker.py')


def archive():
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as out:
        def add(name,raw):
            entry=zipfile.ZipInfo(name);entry.external_attr=0o100644<<16
            out.writestr(entry,raw,compress_type=zipfile.ZIP_DEFLATED)
        add('__main__.py',b'from installer.update.worker import main\nmain()\n')
        add('installer/__init__.py',b'')
        for folder in sorted({str(Path(name).parent) for name in SOURCES}):
            add('installer/'+folder+'/__init__.py',b'')
        for name in SOURCES:add('installer/'+name,(ROOT/'installer'/name).read_bytes())
    return stream.getvalue()
