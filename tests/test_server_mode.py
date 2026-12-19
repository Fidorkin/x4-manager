"""Verify the packaged switch without contacting the public server or a printer."""
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

from installer.build import build, registry
from place_runtime import split


class ServerMode(unittest.TestCase):
    def test_ui_late_response_and_recover(self):
        with tempfile.TemporaryDirectory() as work:
            app=Path(work)/'app'
            build(app)
            css=(app/'core/web/app.css').read_text()
            self.assertIn('.connection-state.server-mode-switch::before',css)
            self.assertIn('left: 75px',css)
            self.assertIn('left: 3px',css)
            self.assertIn('data-mode="unknown"',css)
            self.assertIn('background-image: url("data:image/svg+xml,',css)
            js=app/'rendered.js'
            js.write_bytes(registry.render(app/'core/web/app.js',{}))
            subprocess.run(['node',str(Path(__file__).with_name('server_mode.mjs')),str(js)],check=True)

    def test_http_and_restart_both_layouts(self):
        for external in (False,True):
            with self.subTest(external=external), tempfile.TemporaryDirectory() as work:
                app=Path(work)/'app'
                build(app)
                if external:
                    split(app)
                script=r"""
import json
from threading import Thread
from http.client import HTTPConnection
from unittest.mock import patch
import runtime_paths, api_server as server, manager_cards as m, catalog
from portable import server_online, state_file

http=server.ThreadingHTTPServer(('127.0.0.1',0),server.ManagerAPIHandler)
Thread(target=http.serve_forever,daemon=True).start()
port=http.server_port
def call(method='GET',enabled=None,origin=None,path='/api/manager-cards',action='server-mode'):
    conn=HTTPConnection('127.0.0.1',port,timeout=5)
    body=json.dumps({'enabled':enabled}) if method=='POST' else None
    conn.request(method,path,body=body,headers={'Origin':origin or 'http://127.0.0.1:'+str(port),'X-X4-Action':action})
    result=conn.getresponse();data=json.loads(result.read());conn.close()
    return result.status,data
with patch.object(m,'service',return_value='inactive'),patch.object(m,'fetch',side_effect=OSError('offline fixture')) as remote:
    assert not server_online(m.STATE.parent)
    assert call()[1]['server_enabled'] is False
    assert remote.call_count==0
    assert call('POST',True,origin='https://invalid.example')[0]==403
    assert call('POST','true')[0]==409
    assert not server_online(m.STATE.parent)
    for enabled in (True,False,True,False):
        status,body=call('POST',enabled)
        assert status==200 and body['server_enabled'] is enabled,(status,body)
        assert server_online(m.STATE.parent) is enabled
        before=remote.call_count
        status,body=call()
        assert status==200 and body['server_enabled'] is enabled and body['online'] is False,(status,body)
        assert remote.call_count==before+int(enabled)
        if not enabled:
            with patch.object(catalog,'request') as downloads:
                try: catalog.load(m.STATE.parent,'standard')
                except catalog.CatalogError as err: assert str(err)=='server_disabled'
                else: raise AssertionError('offline catalog loaded')
                downloads.assert_not_called()
    assert state_file(m.STATE.parent,'.server-mode').read_text()=='offline'
    # A successful recent fetch must not suppress a new fetch when re-enabled.
    current=m.installed_state(m.STATE)
    remote.side_effect=None
    remote.return_value=dict(core=m.CORE,revision=current['revision'],catalog=current['catalog'])
    assert call('POST',True)[0]==200
    assert call()[1]['online'] is True
    assert call('POST',False)[0]==200
    before=remote.call_count
    assert call()[1]['online'] is False
    assert remote.call_count==before
    assert call('POST',True)[0]==200
    assert call()[1]['online'] is True and remote.call_count==before+1
    assert call('POST',False)[0]==200
http.shutdown()
"""
                subprocess.run([sys.executable,'-B','-c',script],cwd=str(app/'core'),check=True)
                restart=r"""
import runtime_paths,manager_cards as m
from unittest.mock import patch
with patch.object(m,'fetch') as remote:
    assert m.sync()['server_enabled'] is False
    remote.assert_not_called()
m.portable.set_online(m.STATE.parent,True)
with patch.object(m,'fetch',side_effect=OSError('fixture')) as remote:
    assert m.sync()['server_enabled'] is True
    remote.assert_called_once()
"""
                subprocess.run([sys.executable,'-B','-c',restart],cwd=str(app/'core'),check=True)
                subprocess.run([sys.executable,'-B','-c',
                                'import runtime_paths,manager_cards as m;assert m.server_enabled()'],
                               cwd=str(app/'core'),check=True)
