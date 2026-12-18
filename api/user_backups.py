"""Same-origin, installation-client access to local Manager data backups."""
import json
import os
from pathlib import Path
import re
import stat
import zipfile

import user_backup as b
import user_restore as r

NAME = re.compile(r'user-backup\.[a-f0-9]{32}\.zip')
ACTIONS = {'user-backup-list', 'user-backup-create', 'user-backup-plan', 'user-backup-restore'}


def local_archive(app, name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError('Invalid backup name')
    root = app.parent
    device = root.stat().st_dev
    folder = b.backup_folder(root, device)
    path = folder / name
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_dev != device or info.st_mode & 0o077
            or info.st_size > b.LIMIT + b.META_LIMIT + b.COUNT * 2048):
        raise ValueError('Unsafe backup file')
    return path


def listing(app):
    with b.locked(app) as (root, device):
        folder = b.backup_folder(root, device)
        rows = []
        for path in folder.iterdir():
            if not NAME.fullmatch(path.name):
                continue
            try:
                info = local_archive(app, path.name).lstat()
            except (OSError, ValueError):
                continue
            rows.append(dict(name=path.name, bytes=info.st_size, modified=int(info.st_mtime)))
        rows.sort(key=lambda row: (row['modified'], row['name']), reverse=True)
        return dict(rows=rows[:200], truncated=len(rows)>200)


def action(app, command, body):
    if not isinstance(body, dict):
        raise ValueError('Invalid request')
    if command == 'user-backup-list':
        return listing(app)
    if command == 'user-backup-create':
        if body.get('confirm') is not True:
            raise ValueError('Confirmation required')
        result = b.create(app)
        result['name'] = Path(result.pop('path')).name
        return result
    if command not in ('user-backup-plan', 'user-backup-restore'):
        raise ValueError('Unknown backup action')
    archive = local_archive(app, body.get('name'))
    if command == 'user-backup-plan':
        return r.plan(app, archive)
    selected, token = body.get('groups'), body.get('token')
    if (body.get('confirm') is not True or not isinstance(selected, list)
            or not selected or len(selected)>b.COUNT
            or not all(isinstance(item, str) and len(item)<=512 for item in selected)
            or not isinstance(token, str) or not re.fullmatch('[a-f0-9]{64}', token)):
        raise ValueError('Explicit selection and current plan required')
    result = r.restore(app, archive, selected, expected_plan=token)
    result['safety_backup'] = Path(result['safety_backup']).name
    result['retained_transaction'] = bool(result['retained_transaction'])
    return result


def handle(handler, app, command, length, lock):
    try:
        if not 0 < length <= 1024*1024:
            raise ValueError('Invalid request length')
        raw = handler.rfile.read(length)
        if len(raw) != length:
            raise ValueError('Incomplete request')
        body = json.loads(raw)
        with lock:
            result = action(app, command, body)
        return handler._send_json(200, result)
    except r.PlanChanged:
        return handler._send_json(409, {'error': 'backup_plan_changed'})
    except (BlockingIOError, RuntimeError, ConnectionError, TimeoutError):
        return handler._send_json(409, {'error': 'backup_busy_or_unavailable'})
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile, EOFError, b.c.zlib.error):
        return handler._send_json(400, {'error': 'invalid_user_backup'})
