"""No actual service or printer operations in these tests."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from installer.build import build


class RDPDiagnostics(unittest.TestCase):
    def test_api_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'app'
            build(app)
            code = """
import io, json, threading
from pathlib import Path
from unittest.mock import patch
import runtime_paths; from card_management import manager_cards as m
from rdp import rdp_diagnostics as r
from component_controls import controls
properties='LoadState=loaded\\nUser=xrdp\\nGroup=xrdp\\nActiveState=failed'
with patch.object(r,'debian_version',return_value='10'), patch.object(r,'log_state',return_value='missing'):
    for mount,props,port,expected in [
        ('/dev/zram1 /var/log',properties,'',True),
        ('/dev/zram1 /',properties,'',False),
        ('/dev/zram1 /var/log',properties,None,False),
        ('/dev/zram1 /var/log',properties,'LISTEN',False),
        ('/dev/zram1 /var/log',properties.replace('failed','active'),'',False),
        ('/dev/zram1 /var/log',properties.replace('loaded','not-found'),'',False),
        (None,None,None,False),
    ]:
        with patch.object(r,'output',side_effect=[mount,props,port]):
            report=r.inspect()
            assert report['known_pattern'] is expected and report['can_repair'] is False
class Handler:
    def __init__(self,body):
        self.headers={'X-X4-Action':'rdp-check','Content-Length':str(len(body))}
        self.rfile=io.BytesIO(body)
    def _send_json(self,status,result):
        self.status,self.result=status,result
def deny(h):
    raise PermissionError()
with patch.object(r,'inspect',return_value={'can_repair':False}) as inspect:
    h=Handler(b'{}')
    controls.handle(h,deny,threading.RLock())
    assert h.status==403 and not inspect.called
    h=Handler(b'{"confirm":true}')
    controls.handle(h,lambda h:None,threading.RLock())
    assert h.status==400 and not inspect.called
    h=Handler(b'{}')
    controls.handle(h,lambda h:None,threading.RLock())
    assert h.status==200 and all(h.result[key] is False for key in ('can_repair','can_install','can_remove','can_repositories'))
    with patch.object(controls,'active',return_value=({},{})):
        h=Handler(b'{}')
        controls.handle(h,lambda h:None,threading.RLock())
        assert h.status==400 and inspect.call_count==1
with patch.object(controls.rdp_actions,'handle',return_value={'ok':True}) as operation:
    for body,status in [(b'{}',400),(b'{"confirm":1}',400),(b'{"confirm":true,"path":"/tmp"}',400),(b'{"confirm":true}',200)]:
        h=Handler(body)
        h.headers['X-X4-Action']='rdp-repair'
        controls.handle(h,lambda h:None,threading.RLock())
        assert h.status==status
    operation.assert_called_once_with(runtime_paths.APP,'rdp-repair')
page=m.web_asset(m.ROOT/'web/app.js')
assert b'rdp-check' in page and b'card.x4RdpCheck' in page
Path('../rendered.js').write_bytes(page)
"""
            subprocess.run([sys.executable,'-c',code],cwd=str(app/'core'),check=True)
            subprocess.run(['node','--check',str(app/'rendered.js')],check=True)

if __name__ == '__main__':
    unittest.main()
