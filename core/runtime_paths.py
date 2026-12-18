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
if layout not in (None,'','printer_data\n'):
    raise RuntimeError('Unknown runtime layout')
ROOT = APP.parent if layout is not None else APP
DIAGNOSTICS = (ROOT if layout=='printer_data\n' else APP)/'printer_data'
# A reboot can interrupt a switch between directory exchanges.
if ROOT != APP and (ROOT/'.x4-switch.json').exists():
    expected = json.loads((CORE/'runtime_files.json').read_text())
    for name,digest in expected.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete runtime switch. Run activate.py --recover')
    for name,digest in json.loads((CORE/'printer_data_files.json').read_text()).items():
        if hashlib.sha256((DIAGNOSTICS.parent/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete diagnostic switch. Run activate.py --recover')
sys.path[:0] = [str(ROOT/'api'), str(CORE), str(DIAGNOSTICS), str(APP/'updater'), str(ROOT)]
