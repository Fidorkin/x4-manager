"""Verify the model threshold and persisted selection through real local Manager HTTP."""
import subprocess
import shutil
import sys
import tempfile
from pathlib import Path
import unittest
from installer.build import build
from installer.installation.place_runtime import split

class PrinterSelection(unittest.TestCase):
    def test_ui(self):
        subprocess.run(["node", str(Path(__file__).with_name("printer_selection_ui.mjs"))],check=True)

    def test_macros_visibility_ui(self):
        subprocess.run(["node", str(Path(__file__).with_name("macros_visibility_ui.mjs"))],check=True)

    def test_klipper_config_ui(self):
        subprocess.run(["node", str(Path(__file__).with_name("klipper_config_ui.mjs"))],check=True)

    def test_api_and_persistence(self):
        for external in (False, True):
            with self.subTest(external=external), tempfile.TemporaryDirectory() as work:
                app=Path(work)/'app'
                build(app)
                shutil.copyfile(Path(__file__).with_name("fixtures")/"printer_detection.json",app/"printer_detection/table.json")
                if external: split(app)
                script=r"""
import json
from threading import Thread
from http.client import HTTPConnection
from unittest.mock import patch
import runtime_paths, api_server
from printer_profiles import printer_selection as model
profiles=model.profiles()
assert model.detect(300,profiles)['model']=='x4-pro'
assert model.detect(300.01,profiles)['model']=='x4-plus'
for invalid in (None,False,0,-1,'400',float('nan'),float('inf')):
    assert model.detect(invalid,profiles) is None
from card_management import manager_cards
from pathlib import Path
web=Path(runtime_paths.APP)/'core/web'
markup=manager_cards.web_asset(web/'index.html').decode()
assert markup.count('data-order-id="macros-klipper-config"')==1
card=markup.split('data-order-id="macros-klipper-config"',1)[1].split('</article>',1)[0]
assert 'data-macros-model' not in card and 'Файлы klipper_config' in card
assert 'data-klipper-config' not in card and '<div class="card-body"></div>' in card
assert markup.count('data-order-id="macros-klipper-config-backup"')==1
backup=markup.split('data-order-id="macros-klipper-config-backup"',1)[1].split('</article>',1)[0]
assert 'Резервное копирование klipper_config' in backup and 'data-klipper-config-backup' in backup and 'data-macros-model' not in backup
assert 'klipper_config files' in manager_cards.web_asset(web/'app.js').decode()
items=manager_cards.installed_state(runtime_paths.APP/'manager-cards.json')['items']
assert items['macros-klipper-config']['local_only'] is True
assert items['macros-klipper-config-backup']['local_only'] is True
http=api_server.ThreadingHTTPServer(('127.0.0.1',0),api_server.ManagerAPIHandler)
Thread(target=http.serve_forever,daemon=True).start()
def call(method='GET',body=None,origin=None):
    conn=HTTPConnection('127.0.0.1',http.server_port,timeout=5)
    conn.request(method,'/api/printer-model',body=json.dumps(body) if body is not None else None,headers={'Origin':origin or 'http://127.0.0.1:'+str(http.server_port),'X-X4-Action':'confirm-printer'})
    res=conn.getresponse();data=json.loads(res.read());conn.close();return res.status,data
observed=dict(board='Makerbase mks-pi',z_max=260,kinematics='cartesian',klipper_state='ready')
with patch.object(model,'observation',return_value=observed):
    assert call()[1]['status']=='unselected'
    assert call()[1]['detected']['model']=='x4-pro'
    assert call()[1]['checks']['x4-pro']['status']=='match'
    assert call()[1]['checks']['x4-plus']['rows'][-1]['status']=='mismatch'
    selection=dict(manufacturer='artillery',model='x4-pro',confirm=True)
    assert call('POST',selection,'https://other.invalid')[0]==403
    assert call('POST',dict(selection,confirm=False))[0]==409
    assert call('POST',dict(selection,model='bad'))[0]==409
    assert call('POST',selection)[1]['status']=='match'
    assert model.selection_file(model.APP).is_file()
    observed['board']='unrelated board'
    data=call()[1];assert data['status']=='unknown' and data['detected'] is None
    assert data['candidate']['model']=='x4-pro' and data['selected']['model']=='x4-pro'
    observed['board']='Makerbase mks-pi';observed['kinematics']='corexy'
    assert call()[1]['status']=='unknown'
    observed['kinematics']='cartesian';observed['klipper_state']='shutdown'
    assert call()[1]['status']=='unknown'
    observed['klipper_state']='ready'
    observed['z_max']=400
    assert call()[1]['status']=='mismatch'
    assert call()[1]['selected']['model']=='x4-pro'
    observed['z_max']=None
    assert call()[1]['status']=='unknown'
    assert call()[1]['selected']['model']=='x4-pro'
    assert call('POST',dict(selection,manufacturer='other',model='x4-pro'))[0]==409
    assert call('POST',dict(selection,model='m1-pro'))[1]['status']=='unknown'
    assert call()[1]['selected']['model']=='m1-pro'
    assert call()[1]['checks']['m1-pro']['status']=='unknown'
    assert call('POST',dict(selection,model='other'))[1]['status']=='other'
    assert call('POST',dict(selection,manufacturer='other',model='other'))[1]['status']=='other'
    assert call()[1]['selected']=={'manufacturer':'other','model':'other'}
    observed['z_max']=260
    assert call()[1]['status']=='other'
    assert call('POST',selection)[1]['status']=='match'
http.shutdown()
"""
                subprocess.run([sys.executable,'-B','-c',script],cwd=str(app/'core'),check=True)
                subprocess.run([sys.executable,'-B','-c',"import runtime_paths;from printer_profiles import printer_selection as m;assert m.state(m.APP)['selected']['model']=='x4-pro'"],cwd=str(app/'core'),check=True)
