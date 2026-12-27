"""Read-only comparison with the protected system helper; never installs it."""
import hashlib
from pathlib import Path
import stat

HELPER = Path('/usr/local/sbin/x4-manager-maintenance')
MAX_HELPER = 2 * 1024 * 1024


def digest(path, protected=False):
    path = Path(path)
    try:
        info = path.lstat()
        if path.resolve() != path or not stat.S_ISREG(info.st_mode) or info.st_size > MAX_HELPER:
            return None
        if protected and (info.st_uid != 0 or info.st_mode & 0o022 or info.st_nlink != 1):
            return None
        with path.open('rb') as stream:
            raw = stream.read(MAX_HELPER + 1)
        if len(raw) > MAX_HELPER:
            return None
        return hashlib.sha256(raw).hexdigest()
    except OSError:
        return None


def matches(path, helper=HELPER):
    actual = digest(helper, protected=True)
    return actual is not None and actual == digest(path)


def catalog_matches(catalog, helper=HELPER):
    actual = digest(helper, protected=True)
    return actual is not None and any(row.get('id') == 'x4.uninstaller' and
        row.get('files', {}).get('cleanup.py') == actual for row in catalog.get('components', []))
