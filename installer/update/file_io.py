"""Inspect local files and available storage for component operations."""

import os
from pathlib import Path
import shutil


def space(path, needed):
    if shutil.disk_usage(str(path)).free < needed + 8*1024*1024:
        raise OSError('Not enough free space')


def files(folder, include_dirs=False):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Unsafe directory')
    for root,dirs,names in os.walk(str(folder),onerror=fail):
        for entry in dirs + names:
            path = Path(root) / entry
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError('Unsafe file: '+entry)
            if include_dirs or path.is_file():
                yield path


def fail(err):
    raise err
