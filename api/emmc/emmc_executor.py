"""Privileged eMMC cleanup engine, to be embedded in the trusted maintenance helper.

No network, shell commands, directory traversal from request data or recursive
deletion. The caller must pass a signature-verified policy and a fresh printer
identity. Tests use an isolated filesystem and never invoke physical cleanup.
"""
from contextlib import contextmanager, ExitStack
import fcntl
import os
import stat
from pathlib import Path

from emmc_catalog import allowed_files

LOCK_PATHS = (
    ('var', 'lib', 'dpkg', 'lock-frontend'),
    ('var', 'lib', 'dpkg', 'lock'),
    ('var', 'lib', 'apt', 'lists', 'lock'),
    ('var', 'cache', 'apt', 'archives', 'lock'),
)
APT_DIRECTORY = ('var', 'cache', 'apt')
DIR_FLAGS = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW


class CleanupError(RuntimeError):
    pass


def trusted(info, owner, device, directory=False):
    return ((stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            and info.st_uid == owner and not info.st_mode & 0o022
            and info.st_dev == device and (directory or info.st_nlink == 1))


@contextmanager
def directory(root, parts, owner):
    fd = os.open(str(root), DIR_FLAGS)
    try:
        device = os.fstat(fd).st_dev
        if not trusted(os.fstat(fd), owner, device, True):
            raise CleanupError('unsafe_directory')
        for part in parts:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
            if not trusted(os.fstat(fd), owner, device, True):
                raise CleanupError('unsafe_directory')
        yield fd, device
    finally:
        os.close(fd)


@contextmanager
def apt_locks(root, owner):
    # APT and dpkg use POSIX record locks, not flock. Never remove lock
    # files. A missing, replaced, writable or unopenable lock fails closed.
    with ExitStack() as stack:
        for *parts, name in LOCK_PATHS:
            parent, device = stack.enter_context(directory(root, parts, owner))
            fd = os.open(name, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if not trusted(info, owner, device):
                raise CleanupError('unsafe_apt_lock')
            try:
                fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as err:
                raise CleanupError('apt_busy') from err
            check = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if identity(check) != identity(info):
                raise CleanupError('apt_lock_changed')
        yield


def identity(info):
    return [str(value) for value in (info.st_dev, info.st_ino, info.st_size,
                                     info.st_mtime_ns, info.st_ctime_ns)]


def validate_selection(selection, policy, version, model):
    allowed = allowed_files(policy, version, model)
    if not isinstance(selection, dict) or not selection or len(selection) > len(allowed):
        raise CleanupError('invalid_selection')
    for path, token in selection.items():
        if path not in allowed or not isinstance(token, list) or len(token) != 5:
            raise CleanupError('invalid_selection')
        if any(not isinstance(value, str) or not 1 <= len(value) <= 24 or not value.isascii() or not value.isdigit() for value in token):
            raise CleanupError('invalid_selection')


def delete_verified(policy, version, model, selection, idle, audit,
                    root=Path('/'), owner=0):
    """Delete only the selected, unchanged, signed-policy-approved cache indexes.

    root/owner are injectable ONLY by tests, never through the privileged CLI.
    All candidates are preflighted before any deletion. A late I/O error can
    leave a partial result; each file then has an explicit audited status.
    """
    validate_selection(selection, policy, version, model)
    idle()
    with apt_locks(root, owner), directory(root, APT_DIRECTORY, owner) as (fd, device):
        def inspect(path):
            info = os.stat(Path(path).name, dir_fd=fd, follow_symlinks=False)
            if not trusted(info, owner, device) or identity(info) != selection[path]:
                raise CleanupError('file_changed')
            return info
        for path in selection:
            inspect(path)
        # Recheck printing immediately before the short mutation phase, with
        # all package management locks still held.
        idle()
        results = []
        for path in selection:
            try:
                info = inspect(path)
                audit('attempt', path)
                os.unlink(Path(path).name, dir_fd=fd)
            except (OSError, CleanupError) as err:
                audit('failed', path)
                results.append(dict(path=path, status='failed', reason=str(err)))
                continue
            audit('deleted', path)
            results.append(dict(path=path, status='deleted',
                                allocated_bytes=info.st_blocks*512))
        os.fsync(fd)
        return results


def run_signed(request, keys, version, model, idle, audit, revision_guard,
               root=Path('/'), owner=0):
    """Privileged boundary; a signed envelope is required for every operation."""
    from emmc_catalog import verify
    if not isinstance(request, dict) or set(request) != {'envelope','selection','model'}:
        raise CleanupError('invalid_request')
    if request['model'] != model or not isinstance(request['envelope'], str):
        raise CleanupError('printer_mismatch')
    policy = verify(request['envelope'].encode('utf-8'), keys)
    validate_selection(request['selection'], policy, version, model)
    with revision_guard(policy, request['envelope']):
        return delete_verified(policy, version, model, request['selection'], idle,
                               audit, root, owner)
