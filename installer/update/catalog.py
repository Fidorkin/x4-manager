"""Consume only the X4 API catalog. Never take archive URLs or roles from browser input."""
from contextlib import contextmanager
import http.client
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import components as c
import releases

HOST = 'x4-api.fidorkin.workers.dev'
MODES = ('standard','tester','developer')
ASSETS = {'release-assets.githubusercontent.com','objects.githubusercontent.com','github-releases.githubusercontent.com'}
EXTENSION = re.compile(r'x4\.extension\.[a-z][a-z0-9._-]{0,80}')
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?')


class CatalogError(Exception):
    pass


def settings(app):
    prefs = c.p.storage(app,'data')/'release-mode.json'
    mode = c.p.read(prefs).get('mode') if prefs.is_file() else 'standard'
    return mode if mode in MODES else 'standard'


def online(app):
    if not c.p.server_online(app):
        raise CatalogError('server_disabled')


def request(host,path,limit,token=None,redirect=False,guard=None):
    conn=http.client.HTTPSConnection(host,timeout=15)
    headers={'User-Agent':'X4-Manager/0.5','Accept-Encoding':'identity'}
    if token:
        if host!=HOST:
            raise CatalogError('invalid_destination')
        headers['Authorization']='Bearer '+token
    try:
        conn.request('GET',path,headers=headers)
        response=conn.getresponse()
        if response.status in (301,302,303,307,308) and redirect and not token:
            url=urlsplit(response.getheader('Location',''))
            if url.scheme!='https' or url.netloc not in ASSETS or not url.path.startswith('/'):
                raise CatalogError('invalid_destination')
            return request(url.netloc,url.path+('?'+url.query if url.query else ''),limit,guard=guard)
        if response.status==403 and token:
            raise CatalogError('developer_access_required')
        if response.status!=200:
            raise CatalogError('catalog_unavailable')
        if guard:
            data=bytearray()
            while True:
                guard()
                block=response.read(min(65536,limit+1-len(data)))
                if not block:break
                data.extend(block)
                if len(data)>limit:raise CatalogError('invalid_size')
            guard()
            data=bytes(data)
        else:
            data=response.read(limit+1)
        if len(data)>limit:
            raise CatalogError('invalid_size')
        return data
    finally:
        conn.close()


def validate(row):
    uid,version,tag=row['id'],row['version'],row['tag']
    if (not EXTENSION.fullmatch(uid) or not VERSION.fullmatch(version)
            or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}',tag)
            or not re.fullmatch('[a-f0-9]{64}',row['sha256'])
            or type(row['size']) is not int or not 0<row['size']<=c.LIMIT):
        raise CatalogError('invalid_catalog')
    path='/Fidorkin/x4-manager/releases/download/{}/{}-{}.zip'.format(tag,uid,version)
    if row['url']!='https://github.com'+path:
        raise CatalogError('invalid_destination')
    return path


def load(app,mode):
    online(app)
    if mode not in MODES:
        raise CatalogError('invalid_mode')
    token=os.environ.get('X4_DEVELOPER_TOKEN') if mode=='developer' else None
    if mode=='developer' and (not token or len(token)<32):
        raise CatalogError('developer_access_required')
    raw=request(HOST,'/v1/portable-releases?mode='+mode,1048576,token=token)
    try:
        data=json.loads(raw)
    except (ValueError,RecursionError) as err:
        raise CatalogError('invalid_catalog') from err
    if not isinstance(data,dict) or type(data.get('enabled')) is not bool:
        raise CatalogError('invalid_catalog')
    if not data['enabled']:
        raise CatalogError('updates_disabled')
    if data.get('mode')!=mode or type(data.get('revision')) is not int or not isinstance(data.get('items'),list):
        raise CatalogError('invalid_catalog')
    rows={}
    for row in data['items']:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str):
            raise CatalogError('invalid_catalog')
        if not row['id'].startswith('x4.extension.'):
            continue
        try:
            validate(row)
            status=row['status']
        except (KeyError,TypeError,ValueError) as err:
            raise CatalogError('invalid_catalog') from err
        if status not in ('current','archived','test','development','blocked'):
            raise CatalogError('invalid_catalog')
        if not releases.permitted(status,mode,authorized=bool(token)):
            continue
        key=(row['id'],row['version'])
        if key in rows:
            raise CatalogError('invalid_catalog')
        rows[key]=row
    return data['revision'],rows


def listing(app,mode=None):
    if mode is None:
        mode=settings(app)
    revision,rows=load(app,mode)
    items=[]
    _,active,paths,_=c.p.scan(app)
    installed={i['permanent_id']:i for i in active.values()}
    for (uid,version),row in rows.items():
        if uid not in installed:
            continue
        items.append(dict(id=uid,version=version,installed=installed[uid]['version'],
                          path=str(paths[uid].relative_to(app)),
                          status=row['status'],sha256=row['sha256'],size=row['size']))
    return dict(mode=mode,revision=revision,items=items)


def choose(app,mode,lock):
    if mode not in MODES:
        raise CatalogError('invalid_mode')
    if mode=='developer':
        load(app,mode)
    with lock, (c.p.storage(app,'temp')/'.lock').open('a') as fd:
        c.fcntl.flock(fd,c.fcntl.LOCK_EX)
        c.p.require_no_user_restore(app)
        c.p.write(c.p.storage(app,'data')/'release-mode.json',{'mode':mode})
    return {'mode':mode}


@contextmanager
def download_workspace(app):
    folder=c.p.download_dir(app)
    # Lock the directory itself; archive cleanup uses the same nonblocking lock.
    fd=os.open(str(folder),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        c.fcntl.flock(fd,c.fcntl.LOCK_SH)
        with tempfile.TemporaryDirectory(dir=str(folder),prefix='x4-') as tmp:
            yield Path(tmp)
    finally:
        os.close(fd)


def update(app,body,lock,progress=None):
    if progress: progress("check")
    uid,version=body['id'],body['version']
    mode=settings(app)

    def target_state():
        _,active,paths,issues=c.p.scan(app,initialize=False)
        current=next((x for x in active.values() if x['permanent_id']==uid),None)
        if issues or not current or current['version']!=body['installed'] or current['version']==version:
            raise CatalogError('catalog_changed')
        path=paths[uid]
        relative=str(path.relative_to(app))
        if body.get('path',relative)!=relative:
            raise CatalogError('catalog_changed')
        try:
            info=path.lstat()
        except OSError as err:
            raise CatalogError('catalog_changed') from err
        return relative,info.st_dev,info.st_ino

    def fresh():
        if settings(app)!=mode or body['mode']!=mode:
            raise CatalogError('catalog_changed')
        revision,rows=load(app,mode)
        row=rows.get((uid,version))
        if not row or body['revision']!=revision or row['sha256']!=body['sha256']:
            raise CatalogError('catalog_changed')
        return row
    row=fresh()
    original=target_state()
    c.idle()
    c.space(app,row['size']*3)
    with download_workspace(app) as tmp:
        package=tmp/(uid+'-'+version+'.zip')
        if progress: progress('download')
        from installer.printer_safety.check_print_state import PrintMonitor
        monitor=PrintMonitor(c.idle)
        def guard():
            online(app);monitor()
        guard()
        data=request('github.com',validate(row),row['size'],redirect=True,guard=guard)
        guard()
        if progress: progress('verify')
        if len(data)!=row['size']:
            raise CatalogError('invalid_size')
        package.write_bytes(data)
        if c.checksum(package)!=row['sha256']:
            raise CatalogError('checksum_mismatch')
        if fresh()!=row:
            raise CatalogError('catalog_changed')
        with lock, (c.p.storage(app,'temp')/'.lock').open('a') as fd:
            c.fcntl.flock(fd,c.fcntl.LOCK_EX)
            c.p.require_no_user_restore(app)
            online(app)
            if settings(app)!=mode:
                raise CatalogError('catalog_changed')
            if target_state()!=original:
                raise CatalogError('catalog_changed')
            if progress:
                releases.apply(app,original[0],package,row,mode,authorized=mode=='developer',progress=progress)
            else:
                releases.apply(app,original[0],package,row,mode,authorized=mode=='developer')
    return {'ok':True}
