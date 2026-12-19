"""Read-only inventory of fixed APT cache indexes on the root filesystem."""
import os
import stat
from pathlib import Path

from emmc_catalog import allowed_files, VERSIONS, MODELS


def debian_version(path=Path('/etc/os-release')):
    values = {}
    try:
        for line in path.read_text().splitlines():
            key, sep, value = line.partition('=')
            if sep and key in ('ID','VERSION_ID'):
                if key in values:
                    return None
                values[key] = value.strip('"\'')
    except (OSError, UnicodeError):
        return None
    version = values.get('VERSION_ID')
    return version if values.get('ID') == 'debian' and version in VERSIONS else None


def scan(policy, version, model, root=Path('/'), owner=0):
    """The root/owner parameters exist for isolated tests, not HTTP inputs.
    Results are informational, never tokens authorizing deletion.
    """
    if version not in VERSIONS or model not in MODELS:
        return []
    allowed = allowed_files(policy, version, model)
    if not allowed:
        return []
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(str(root), flags)
    try:
        device = os.fstat(fd).st_dev
        for part in ('var','cache','apt'):
            try:
                child = os.open(part, flags, dir_fd=fd)
            except OSError:
                return []
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if info.st_uid != owner or info.st_mode & 0o022 or info.st_dev != device:
                return []
        rows = []
        for path in allowed:
            try:
                info = os.stat(Path(path).name, dir_fd=fd, follow_symlinks=False)
            except OSError:
                continue
            if (stat.S_ISREG(info.st_mode) and info.st_uid == owner
                    and not info.st_mode & 0o022 and info.st_nlink == 1
                    and info.st_dev == device):
                rows.append(dict(path=path, size_bytes=info.st_size,
                                 allocated_bytes=info.st_blocks*512,
                                 identity=[str(value) for value in (info.st_dev,info.st_ino,info.st_size,
                                           info.st_mtime_ns,info.st_ctime_ns)]))
        return rows
    finally:
        os.close(fd)
