"""Remove the workspace's API launcher when it matches the installed kit."""
import hashlib
import os
import stat

_DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW
_NAME = 'start_HTTP_server.py'


def remove(workspace, digest):
    if digest is None:
        return
    root = os.open(str(workspace), _DIRECTORY)
    try:
        try:
            api = os.open('api', _DIRECTORY, dir_fd=root)
        except OSError:
            return
        try:
            try:
                fd = os.open(_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=api)
            except OSError:
                return
            with os.fdopen(fd, 'rb') as launcher:
                old = os.fstat(launcher.fileno())
                if not stat.S_ISREG(old.st_mode) or old.st_size > 65536:
                    return
                if hashlib.sha256(launcher.read(65537)).hexdigest() != digest:
                    return
            try:
                current = os.stat(_NAME, dir_fd=api, follow_symlinks=False)
                if (old.st_ino, old.st_dev, old.st_ctime_ns) == (
                    current.st_ino, current.st_dev, current.st_ctime_ns
                ):
                    os.unlink(_NAME, dir_fd=api)
            except FileNotFoundError:
                pass
        finally:
            os.close(api)
        try:
            os.rmdir('api', dir_fd=root)
        except OSError:
            pass
    finally:
        os.close(root)
