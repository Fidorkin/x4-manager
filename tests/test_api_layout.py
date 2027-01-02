"""Regression tests for the modular API and migration from the flat release."""
import ast
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from installer.build import build
from installer.installation.place_runtime import split
from installer.verification.local_inventory import Inventory, plan
from installer.installation.candidate import assemble
from installer.verification.manifest import artifact_name
import test_online_update_foundation as fixtures

ROOT = Path(__file__).resolve().parents[1]


class Layout(unittest.TestCase):
    def test_api_groups_and_isolated_maintenance(self):
        with tempfile.TemporaryDirectory() as work:
            app = Path(work) / 'app'
            build(app)
            expected = {'start_HTTP_server.py', 'http_server', 'card_management',
                        'emmc', 'rdp', 'printer_profiles', 'file_catalog',
                        'operations', 'component_controls', 'backup_operations',
                        'update_recovery','printer_status','manager_size'}
            self.assertEqual({p.name for p in (app/'api').iterdir()}, expected)
            self.assertFalse((app/'api/printer_profiles/artillery.json').exists())
            for name in ('http_server/routes.py','card_management/manager_cards.py',
                         'emmc/cleanup/emmc_cleanup.py','emmc/cleanup/emmc_executor.py',
                         'emmc/expansion/emmc_expansion.py','emmc/expansion/emmc_expand_executor.py',
                         'emmc/policy/emmc_trust.py','emmc/policy/emmc_baseline.json',
                         'rdp/packages/rdp_packages.py','rdp/packages/rdp_repositories.py'):
                self.assertTrue((app/'api'/name).is_file(),name)
            self.assertEqual({p.name for p in (app/'api/emmc').glob('*.py')},
                             {'__init__.py','emmc_actions.py','emmc_diagnostics.py','emmc_capacity.py','emmc_privileged.py'})
            code = """
import runtime_paths
from printer_profiles import printer_selection as m
from file_catalog.file_catalog import directory
from update_recovery import online_updates
from emmc import emmc_actions
from rdp import rdp_actions
from backup_operations import user_backups, klipper_actions
assert "klipper-config-backup" in klipper_actions.ACTIONS
from component_controls import controls
from unittest.mock import patch, Mock
from threading import RLock
handler=Mock();handler.headers={"X-X4-Action":"klipper-config-list","Content-Length":"2"}
with patch.object(controls,'active',return_value=({},{"macros-klipper-config":{}},{},[])), patch.object(klipper_actions,'handle') as operation:
    controls.handle(handler,lambda _:None,RLock())
    operation.assert_not_called()
    handler._send_json.assert_called_with(400,{'error':'invalid_component'})
with patch.object(controls,'active',return_value=({},{"macros-klipper-config-backup":{}},{},[])), patch.object(klipper_actions,'handle',return_value='backup') as operation:
    assert controls.handle(handler,lambda _:None,RLock())=='backup'
    operation.assert_called_once()
profiles=m.profiles()
assert [[v['id'] for v in x['models']] for x in profiles]==[['x4-pro','x4-plus','m1-pro','other'],['other']]
assert m.detect(300,profiles)['model']=='x4-pro'
assert m.detect(301,profiles)['model']=='x4-plus'
rows=directory(runtime_paths.ROOT,'api/printer_profiles/profiles/Artillery/models')['entries']
assert len(rows)==3 and any('M1 Pro' in r['description']['ru'] for r in rows)
"""
            subprocess.run([sys.executable,'-I','-B','-c','import sys;sys.path.insert(0,sys.argv[1]);'+code,str(app/'core')],check=True)
            helper=ast.parse((app/'uninstaller/cleanup.py').read_text())
            sources=next(ast.literal_eval(n.value) for n in helper.body if isinstance(n,ast.Assign)
                         and n.targets[0].id=='EMMC_SOURCES')
            # Verify that every embedded module loads without importing any writable API package.
            script="""
import sys, types, json
for name,source in json.load(sys.stdin):
    module=types.ModuleType(name)
    sys.modules[name]=module
    exec(compile(source,name+'.py','exec'),module.__dict__)
assert 'rdp_packages' in sys.modules and 'emmc_privileged' in sys.modules and 'emmc_capacity' in sys.modules and 'detection' in sys.modules
assert all(p not in sys.modules for p in ('emmc','rdp','operations'))
"""
            subprocess.run([sys.executable,'-I','-B','-c',script],input=json.dumps(sources).encode(),check=True)


class PreviousLayout(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download

    def test_update_from_flat_api(self):
        root=self.work/'previous';root.mkdir()
        app=root/'app';app.mkdir()
        with zipfile.ZipFile(ROOT/'artifacts/x4-manager-test-kit-0.48.3-dev.zip') as kit:
            with zipfile.ZipFile(io.BytesIO(kit.read('x4.manager-0.48.3-dev.zip'))) as old:
                old.extractall(app)
        split(app)
        self.assertTrue((root/'api/printer_selection.py').exists())
        (root/'data/printer_selection.json').write_text('{"manufacturer":"artillery","model":"x4-pro"}')
        candidate=root/'temp/candidate'
        tasks=assemble(self.catalog,Inventory(root),candidate,lambda:True,lambda:None,self.download)
        self.assertEqual({task['id'] for task in tasks if task['download']},
                         {'x4.core','x4.api','x4.installer','x4.uninstaller','x4.printer-detection',
                          'x4.extension.file-catalog','x4.extension.emmc','x4.extension.rdp',
                          'x4.module.settings','x4.extension.update-recovery',
                          'x4.extension.klipper','x4.extension.fluidd','x4.extension.trash',
                          'x4.extension.user-backups','x4.extension.work-mode','x4.extension.interface-transfer',
                          'x4.extension.printer','x4.extension.linux','x4.module.klipper-config',
                          'x4.extension.macros-x4-pro','x4.extension.macros-x4-plus','x4.extension.macros-m1-pro',
                          'x4.extension.klipper-config_files','x4.extension.klipper-config_backup'})
        self.assertFalse((candidate/'api/printer_selection.py').exists())
        self.assertTrue((candidate/'api/printer_profiles/printer_selection.py').is_file())
        # Transactional activation must replace the whole API directory, keeping the
        # user's printer choice intact and the previous API available in rollback.
        from test_online_update_activation import FakeService
        from installer.recovery.activation import activate
        service=FakeService(root)
        backup=activate(root,candidate,self.catalog,service,lambda:True,lambda:None,lambda *a:None)
        self.assertFalse((root/'api/printer_selection.py').exists())
        self.assertTrue((backup/'api/printer_selection.py').exists())
        self.assertEqual(json.loads((root/'data/printer_selection.json').read_text())['model'],'x4-pro')
        self.assertTrue((root/'app/printer_detection/table.json').is_file())
        self.assert_selection(root,'x4-pro')

    def assert_selection(self, root, model):
        script = "import runtime_paths; from printer_profiles import printer_selection as m; assert m.state(m.APP)['selected']['model']=="+repr(model)
        subprocess.run([sys.executable,'-I','-B','-c','import sys; sys.path.insert(0,sys.argv[1]);'+script,
                        str(root/'app/core')],check=True)

    def test_update_from_grouped_api(self):
        root=self.work/'previous_grouped';root.mkdir()
        app=root/'app';app.mkdir()
        with zipfile.ZipFile(ROOT/'artifacts/x4-manager-test-kit-0.48.4-dev.zip') as kit:
            with zipfile.ZipFile(io.BytesIO(kit.read('x4.manager-0.48.4-dev.zip'))) as old:
                old.extractall(app)
        split(app)
        self.assertTrue((root/'api/routes.py').is_file())
        selection=root/'data/printer_profiles.printer_selection.json'
        (root/'data/printer_selection.json').write_text('{"manufacturer":"artillery","model":"x4-pro"}')
        selection.write_text('{"manufacturer":"artillery","model":"x4-plus"}')
        candidate=root/'temp/candidate'
        tasks=assemble(self.catalog,Inventory(root),candidate,lambda:True,lambda:None,self.download)
        self.assertEqual({task['id'] for task in tasks if task['download']},
                         {'x4.core','x4.api','x4.installer','x4.uninstaller','x4.printer-detection',
                          'x4.extension.file-catalog','x4.extension.emmc','x4.extension.rdp',
                          'x4.module.settings','x4.extension.update-recovery',
                          'x4.extension.klipper','x4.extension.fluidd','x4.extension.trash',
                          'x4.extension.user-backups','x4.extension.work-mode','x4.extension.interface-transfer',
                          'x4.extension.printer','x4.extension.linux','x4.module.klipper-config',
                          'x4.extension.macros-x4-pro','x4.extension.macros-x4-plus','x4.extension.macros-m1-pro',
                          'x4.extension.klipper-config_files','x4.extension.klipper-config_backup'})
        from test_online_update_activation import FakeService
        from installer.recovery.activation import activate
        backup=activate(root,candidate,self.catalog,FakeService(root),lambda:True,lambda:None,lambda *a:None)
        self.assertTrue((root/'api/http_server/routes.py').is_file())
        self.assertTrue((root/'api/card_management/manager_cards.py').is_file())
        self.assertFalse((root/'api/routes.py').exists())
        self.assertTrue((backup/'api/routes.py').is_file())
        self.assertEqual(json.loads(selection.read_text())['model'],'x4-plus')
        self.assertTrue((root/'app/printer_detection/table.json').is_file())
        self.assert_selection(root,'x4-plus')
