import json
from pathlib import Path
import tempfile
import sys
import subprocess
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.build import build


class Web(unittest.TestCase):
    def test_api(self):
        with tempfile.TemporaryDirectory() as work:
            app = Path(work)/'app'
            build(app)
            subprocess.check_call([sys.executable,'-c',r'''
import api_server as server
import manager_cards as m
import controls
import json
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
m.save(m.UNINSTALL_CLIENT,{'address':'127.0.0.1'})
http = server.ThreadingHTTPServer(('127.0.0.1',0),server.ManagerAPIHandler)
Thread(target=http.serve_forever,daemon=True).start()
port = http.server_port
def call(method,path,op='',origin=None,data=b'{}',extra=None):
    con=HTTPConnection('127.0.0.1',port,timeout=5)
    headers={'Origin':origin or 'http://127.0.0.1:'+str(port),'X-X4-Action':op}
    headers.update(extra or {})
    con.request(method,path,body=data if method=='POST' else None,headers=headers)
    r=con.getresponse()
    content=r.read()
    con.close()
    return r.status,content
for path in ('/','/app.js','/app.css','/api/manager-cards','/api/system'):
    st,data=call('GET',path)
    assert st==200,(path,st,data[:90])
assert call('POST','/api/components','list','https://invalid.example')[0]==403
st,data=call('POST','/api/components','list')
assert st==200 and len(json.loads(data)['rows'])==15,(st,len(data))
target=json.dumps({'path':'modules/System/Klipper','confirm':True})
st,blob=call('POST','/api/components','export',data=target)
assert st==200 and blob[:2]==b'PK'
with patch.object(controls.c,'idle'):
    assert call('POST','/api/components','install',data=blob,extra={'X-X4-Module':b'modules/System'.hex()})[0]==200
    assert len(m.sync()['items'])==13
    assert call('POST','/api/components','trash',data=target)[0]==200
    assert len(m.sync()['items'])==12
    token=next((m.STATE.parent/'trash').iterdir()).name
    assert call('POST','/api/components','restore',data=json.dumps({'path':token,'confirm':True}))[0]==200
    assert len(m.sync()['items'])==13
http.shutdown()
http.server_close()
'''],cwd=str(app/'core'))
