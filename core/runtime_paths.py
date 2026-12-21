"""Resolve both bundled and versioned split runtime layouts."""
from pathlib import Path
import sys
import hashlib
import json

CORE = Path(__file__).resolve().parent
APP = CORE.parent
MARKER = APP/'.split_runtime'
if MARKER.is_symlink():
    raise RuntimeError('Unsafe runtime marker')
layout = MARKER.read_text() if MARKER.is_file() else None
SERVICE_LAYOUT = 'printer_data\nservices\n'
STATE_LAYOUT = SERVICE_LAYOUT+'state\n'
STORAGE_LAYOUT = STATE_LAYOUT+'storage\n'
DOWNLOAD_LAYOUT = STORAGE_LAYOUT+'download\n'
if layout not in (None,'','printer_data\n',SERVICE_LAYOUT,STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT):
    raise RuntimeError('Unknown runtime layout')
ROOT = APP.parent if layout is not None else APP
DIAGNOSTICS = (ROOT if layout in ('printer_data\n',SERVICE_LAYOUT,STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT) else APP)/'printer_data'
SERVICES = ROOT if layout in (SERVICE_LAYOUT,STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT) else APP
UPDATER = SERVICES/'installer'/'update'
INSTALLER = SERVICES/'installer'
UNINSTALLER = SERVICES/'uninstaller'
# User data restoration uses the same workspace journal as app switching.
# Do not start a local API against a partially restored data set.
if APP.name=='app':
    import portable
    portable.require_no_user_restore(APP)
# A reboot can interrupt a switch between directory exchanges.
if ROOT != APP and (ROOT/'.x4-switch.json').exists():
    if layout in (STORAGE_LAYOUT,DOWNLOAD_LAYOUT):
        journal=json.loads((ROOT/'.x4-switch.json').read_text())
        def identity(path):
            if not path.exists() and not path.is_symlink():return None
            if path.resolve()!=path or not path.is_dir():
                raise RuntimeError('Unsafe runtime directory during recovery')
            info=path.stat()
            return [info.st_dev,info.st_ino]
        current=identity(APP)
        side='old' if current==journal['old'] else 'new' if current==journal['new'] else None
        if side is None:
            raise RuntimeError('Incomplete storage switch. Run activate.py --recover')
        others=journal.get('runtime',{})
        names={'api','adapter','printer_data','installer','uninstaller','data','logs','temp','trash','backups/components'}
        if (others and set(others) not in (names,names|{'updater'})) or (journal['new'] is not None and not others):
            raise RuntimeError('Invalid storage switch. Run activate.py --recover')
        for name,pair in others.items():
            if identity(ROOT/name)!=pair[side]:
                raise RuntimeError('Incomplete storage switch. Run activate.py --recover')
    expected = json.loads((CORE/'runtime_files.json').read_text())
    for name,digest in expected.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete runtime switch. Run activate.py --recover')
    for name,digest in json.loads((CORE/'printer_data_files.json').read_text()).items():
        if hashlib.sha256((DIAGNOSTICS.parent/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete diagnostic switch. Run activate.py --recover')
    if layout in (SERVICE_LAYOUT,STATE_LAYOUT,STORAGE_LAYOUT,DOWNLOAD_LAYOUT):
        for name,digest in json.loads((CORE/'service_files.json').read_text()).items():
            if hashlib.sha256((SERVICES/name).read_bytes()).hexdigest()!=digest:
                raise RuntimeError('Incomplete service-directory switch. Run activate.py --recover')
sys.path[:0] = [str(ROOT/'api'), str(CORE), str(DIAGNOSTICS), str(UPDATER), str(INSTALLER/'backup'), str(INSTALLER/'recovery'), str(INSTALLER/'legacy'), str(INSTALLER), str(ROOT)]
