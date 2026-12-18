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
if layout not in (None,'','printer_data\n',SERVICE_LAYOUT,STATE_LAYOUT):
    raise RuntimeError('Unknown runtime layout')
ROOT = APP.parent if layout is not None else APP
DIAGNOSTICS = (ROOT if layout in ('printer_data\n',SERVICE_LAYOUT,STATE_LAYOUT) else APP)/'printer_data'
SERVICES = ROOT if layout in (SERVICE_LAYOUT,STATE_LAYOUT) else APP
UPDATER = SERVICES/'updater'
INSTALLER = SERVICES/'installer'
UNINSTALLER = SERVICES/'uninstaller'
# A reboot can interrupt a switch between directory exchanges.
if ROOT != APP and (ROOT/'.x4-switch.json').exists():
    expected = json.loads((CORE/'runtime_files.json').read_text())
    for name,digest in expected.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete runtime switch. Run activate.py --recover')
    for name,digest in json.loads((CORE/'printer_data_files.json').read_text()).items():
        if hashlib.sha256((DIAGNOSTICS.parent/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete diagnostic switch. Run activate.py --recover')
    if layout in (SERVICE_LAYOUT,STATE_LAYOUT):
        for name,digest in json.loads((CORE/'service_files.json').read_text()).items():
            if hashlib.sha256((SERVICES/name).read_bytes()).hexdigest()!=digest:
                raise RuntimeError('Incomplete service-directory switch. Run activate.py --recover')
sys.path[:0] = [str(ROOT/'api'), str(CORE), str(DIAGNOSTICS), str(UPDATER), str(ROOT)]
