"""Read-only, lazy directory catalog confined to the installed Manager root."""
import json
import os
from pathlib import Path
import stat
from urllib.parse import parse_qs, quote_from_bytes, unquote_to_bytes

FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
DESCRIPTION_FILE = Path(__file__).with_name('file_catalog_descriptions.json')


def safe_parts(path):
    if not isinstance(path, str) or len(path) > 16000:
        raise ValueError('invalid path')
    parts = [unquote_to_bytes(v) for v in path.split('/')] if path else []
    if any(not v or v in (b'.', b'..') or b'/' in v or b'\x00' in v for v in parts):
        raise ValueError('invalid path')
    return parts


def descriptions():
    return json.loads(DESCRIPTION_FILE.read_text(encoding='utf-8'))


def describe(relative, kind, table):
    name = relative.rsplit('/',1)[-1]
    if kind == 'link':
        return table['types']['link']
    normalized = relative[4:] if relative.startswith('app/') else relative
    if normalized in table['paths']:
        return table['paths'][normalized]
    if name in table['names']:
        return table['names'][name]
    if kind != 'directory':
        suffix = Path(name).suffix.lower()
        if suffix in table['types']:
            return table['types'][suffix]
    return table['types'][kind]


def directory(root, path=''):
    """Open each child with O_NOFOLLOW; never read listed file contents."""
    parts = safe_parts(path)
    table = descriptions()
    fd = os.open(str(root), FLAGS)
    try:
        for part in parts:
            child = os.open(part, FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        rows = []
        prefix = '/'.join(quote_from_bytes(p, safe='') for p in parts)
        display_prefix = '/'.join(p.decode('utf-8','replace') for p in parts)
        with os.scandir(fd) as entries:
            for entry in entries:
                raw = os.fsencode(entry.name)
                name = raw.decode('utf-8','replace')
                try:
                    mode = entry.stat(follow_symlinks=False).st_mode
                    kind = ('directory' if stat.S_ISDIR(mode) else 'link' if stat.S_ISLNK(mode)
                            else 'file' if stat.S_ISREG(mode) else 'special')
                except FileNotFoundError:
                    continue
                relative = '/'.join(filter(None,(display_prefix,name)))
                token = '/'.join(filter(None,(prefix,quote_from_bytes(raw,safe=''))))
                rows.append(dict(name=name,kind=kind,path=token,
                                 description=describe(relative,kind,table)))
        rows.sort(key=lambda r:(r['kind'] != 'directory',r['name'].casefold(),r['path']))
        return {'entries':rows}
    finally:
        os.close(fd)


def handle(handler, query):
    # A same-origin custom header prevents ordinary cross-origin browser reads.
    if handler.headers.get('X-X4-Catalog') != '1':
        return handler._send_json(403,{'error':'catalog_header_required'})
    try:
        values = parse_qs(query, keep_blank_values=True)
        if set(values)-{'path'} or len(values.get('path',[''])) != 1 or len(query)>50000:
            raise ValueError('invalid query')
        from runtime_paths import ROOT
        result = directory(ROOT, values.get('path',[''])[0])
    except ValueError:
        return handler._send_json(400,{'error':'invalid_catalog_path'})
    except OSError:
        return handler._send_json(404,{'error':'catalog_directory_unavailable'})
    return handler._send_json(200,result)
