"""Create, inspect and unpack component ZIP archives."""

import hashlib
from pathlib import Path
import shutil
import stat
import zipfile

if __package__:
    from .file_io import files, space
else:
    from file_io import files, space

LIMIT = 32 * 1024 * 1024


def archive(folder, target, private=False):
    with zipfile.ZipFile(str(target),'x',zipfile.ZIP_DEFLATED) as out:
        for path in files(folder):
            rel = path.relative_to(folder)
            if private or rel.parts[0] != 'data':
                out.write(str(path),str(rel))


def unpack(path, dest, keep_dirs=False):
    with zipfile.ZipFile(path) as src:
        entries = src.infolist()
        size = sum(f.file_size for f in entries)
        if size > LIMIT or len(entries)>1024:
            raise ValueError('Archive limit')
        space(dest,size)
        for f in entries:
            name = Path(f.filename)
            if (not name.parts or name.is_absolute() or '..' in name.parts or '\\' in f.filename
                    or stat.S_ISLNK(f.external_attr >> 16) or len(name.parts)>12):
                raise ValueError('Invalid ZIP entry')
            if f.is_dir():
                if keep_dirs:
                    (dest/name).mkdir(parents=True,exist_ok=True)
                continue
            dst = dest / name
            dst.parent.mkdir(exist_ok=True,parents=True)
            with dst.open('xb') as stream, src.open(f) as raw:
                shutil.copyfileobj(raw,stream)


def checksum(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()
