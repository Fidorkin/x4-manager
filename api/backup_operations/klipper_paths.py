"""Resolve the active local Moonraker config root, never a request-supplied path."""
from http.client import HTTPConnection
import json
from pathlib import Path


def config_root(manager_root, connection=HTTPConnection):
    conn = connection('127.0.0.1', 7125, timeout=3)
    try:
        conn.request('GET', '/server/files/roots')
        response = conn.getresponse()
        raw = response.read(65537)
        if response.status != 200 or len(raw)>65536:
            raise ValueError('config_root_unavailable')
        roots = json.loads(raw)['result']
        matches = [r['path'] for r in roots if r.get('name')=='config']
    finally:
        conn.close()
    if len(matches)!=1 or not isinstance(matches[0],str):
        raise ValueError('config_root_unavailable')
    path = Path(matches[0])
    if not path.is_absolute():
        raise ValueError('config_root_unavailable')
    path = path.resolve(strict=True)
    home = manager_root.parent.resolve()
    # Do not back up the entire home, a system directory, or Manager recursively.
    if (home not in path.parents or manager_root in path.parents or path in manager_root.parents
            or path==manager_root or not path.is_dir()
            or not ((path/'printer.cfg').is_file() or (path/'printer.cfg').is_symlink())):
        raise ValueError('config_root_unavailable')
    return path
