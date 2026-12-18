"""Resolve a bundled kit or a split installation relative to its own core."""
from pathlib import Path
import sys
import hashlib
import json

CORE = Path(__file__).resolve().parent
APP = CORE.parent
ROOT = APP.parent if (APP/'.split_runtime').is_file() else APP
# A reboot can interrupt a switch between directory exchanges.
if ROOT != APP and (ROOT/'.x4-switch.json').exists():
    for name,digest in json.loads((CORE/'runtime_files.json').read_text()).items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Incomplete runtime switch. Run activate.py --recover')
sys.path[:0] = [str(ROOT/'api'), str(CORE), str(ROOT)]
