"""Catalog tests against the assembled application, not the legacy shell."""
from pathlib import Path
import sys
import tempfile
import unittest
import subprocess
import json
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.package import package


class FileCatalog(unittest.TestCase):
    def test_installed_api_and_rendered_card(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'x4-manager'
            dist=Path(work)/'dist'
            package(dist)
            with zipfile.ZipFile(next(dist.glob('x4.manager-*.zip'))) as kit:
                kit.extractall(root)
            code=r"""
import runtime_paths; from card_management import manager_cards as m; import api_server as server
from file_catalog.file_catalog import directory
from threading import Thread
from pathlib import Path
from http.client import HTTPConnection
import json
import os
root=runtime_paths.ROOT
outside=root.parent/'outside'
outside.mkdir()
(outside/'secret').write_text('never read')
(root/'outside-link').symlink_to(outside,target_is_directory=True)
(root/'data'/'hidden name #%.txt').write_text('never return this body')
(root/'data'/'.hidden').mkdir()
(root/'data'/'.hidden'/'inside.txt').touch()
http=server.ThreadingHTTPServer(('127.0.0.1',0),server.ManagerAPIHandler)
Thread(target=http.serve_forever,daemon=True).start()
def call(path,header=True,method='GET'):
    c=HTTPConnection('127.0.0.1',http.server_port)
    c.request(method,path,headers={'X-X4-Catalog':'1'} if header else {})
    r=c.getresponse(); body=r.read(); c.close()
    return r.status,body
try:
    status,page=call('/')
    assert status==200 and b'data-order-id="settings-file-catalog"' in page.split(b'data-view="settings"')[1].split(b'id="module-card-editor"')[0]
    assert b'/api/file-catalog' in call('/app.js')[1]
    assert b'.file-catalog-tree' in call('/app.css')[1]
    assert m.sync()['items']['settings-file-catalog']['local_only'] is True
    assert call('/api/file-catalog',False)[0]==403
    assert call('/api/file-catalog',True,'POST')[0]==405
    st,body=call('/api/file-catalog')
    assert st==200
    entries={x['name']:x for x in json.loads(body)['entries']}
    assert entries['outside-link']['kind']=='link'
    assert all(x['description']['ru'] and x['description']['en'] for x in entries.values())
    assert call('/api/file-catalog?path=outside-link')[0]==404
    assert call('/api/file-catalog?path=../outside')[0]==400
    assert call('/api/file-catalog?path=%252e%252e%2Foutside')[0]==400
    assert call('/api/file-catalog?path=%2Fetc')[0]==400
    assert call('/api/file-catalog?path=data&path=core')[0]==400
    assert call('/api/file-catalog?path=data')[0]==200
    assert b'never return this body' not in call('/api/file-catalog?path=data')[1]
    names={x['name'] for x in directory(root,'data')['entries']}
    assert {'hidden name #%.txt','.hidden'} <= names
    # Describe the same core file in split or unsplit layout.
    from file_catalog.file_catalog import describe,descriptions
    assert describe('app/core/web/app.js','file',descriptions())==describe('core/web/app.js','file',descriptions())
finally:
    http.shutdown()
"""
            subprocess.run([sys.executable,'-B','-c',code],cwd=root/'core',check=True)
