"""Transactional activation in temporary directories, using a fake service."""
import copy
import json
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_online_update_foundation as fixtures
from installer.printer_safety.check_print_state import PrintBlocked
from installer.recovery import activation as a
from installer.installation.candidate import assemble
from installer.verification.local_inventory import Inventory, plan
from installer.recovery.fs_ops import identity


class FakeService:
    def __init__(self,root,fail=False):
        self.root=root;self.old=identity(root/'app');self.fail=fail;self.running=True;self.calls=[]

    def control(self,action):
        self.calls.append(action);self.running=action in ('start','rollback-start')

    def verify(self,app,info):
        assert self.running
        if self.fail and identity(app)!=self.old:raise RuntimeError('new_manager_unhealthy')


class Activation(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download
    fresh=fixtures.Release.fresh
    def installed(self):
        root=fixtures.Release.installed(self)
        for name in ('data','logs','temp','trash'):(root/'app'/name).rename(root/name)
        (root/'backups').mkdir();(root/'app/backups').rename(root/'backups/components')
        (root/'download').mkdir(exist_ok=True)
        (root/'data/preferences.json').write_text('{"keep":true}')
        (root/'logs/user.log').write_text('keep')
        (root/'backups/components/user.bak').write_text('keep')
        (root/'uninstaller/.uninstall-client').write_text('client')
        (root/'app/.server-mode').unlink()
        (root/'app/.maintenance-password').write_text('private-credential')
        (root/'app/.maintenance-password').chmod(0o600)
        return root

    def staged(self,root,catalog=None):
        target=root/'temp/candidate'
        assemble(catalog or self.catalog,Inventory(root),target,lambda:True,lambda:None,self.download)
        return target

    def identities(self,root):
        return {name:identity(root/name) for name in a.SWITCH+a.STORAGE}

    def run_activation(self,root,candidate,service=None,catalog=None,guard=lambda:None,report=lambda *a:None):
        return a.activate(root,candidate,catalog or self.catalog,service or FakeService(root),lambda:True,guard,report)

    def startup_gate(self,root):
        return subprocess.run([sys.executable,'-I','-B','-c',
            'import sys; sys.path.insert(0,sys.argv[1]); import runtime_paths',
            str(root/'app/core')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)

    def test_activation_preserves_id_layout_user_data_and_reuses_overrides(self):
        root=self.installed();old=self.identities(root)
        ext=root/'app/core/modules/equipment/My_Klipper'
        (root/'app/core/modules/system/klipper').rename(ext)
        (ext/'data').mkdir(exist_ok=True);(ext/'data/personal.json').write_text('{"foo":1}')
        trans=ext/'languages/ru.json';labels=json.loads(trans.read_bytes());labels['personal']='мой текст';trans.write_text(json.dumps(labels))
        info=ext/'extension.json';data=json.loads(info.read_bytes());data['disabled']=True;info.write_text(json.dumps(data))
        candidate=self.staged(root)
        service=FakeService(root)
        backup=self.run_activation(root,candidate,service)
        self.assertTrue(service.running);self.assertEqual(service.calls,['stop','start'])
        self.assertNotEqual(identity(root/'app'),old['app'])
        self.assertEqual(identity(backup/'app'),old['app'])
        self.assertEqual(json.loads((ext/'data/personal.json').read_bytes()),{'foo':1})
        self.assertEqual(json.loads(trans.read_bytes())['personal'],'мой текст')
        self.assertTrue(json.loads(info.read_bytes())['disabled'])
        self.assertEqual((root/'uninstaller/.uninstall-client').read_text(),'client')
        self.assertEqual((root/'app/.maintenance-password').read_text(),'private-credential')
        self.assertEqual((root/'app/.maintenance-password').stat().st_mode & 0o777,0o600)
        for name in a.STORAGE:self.assertEqual(identity(root/name),old[name])
        self.assertEqual((root/'data/preferences.json').read_text(),'{"keep":true}')
        self.assertEqual((root/'logs/user.log').read_text(),'keep')
        self.assertFalse((root/a.JOURNAL).exists())
        result=self.startup_gate(root);self.assertEqual(result.returncode,0,result.stderr)
        self.downloads.clear()
        self.staged(root)
        self.assertEqual(self.downloads,[])

    def test_rename_klipper_config_component_preserves_data(self):
        root=self.installed()
        old_id='x4.extension.macros-klipper-config'
        new_id='x4.extension.klipper-config_files'
        folder=root/'app/core/modules/klipper_config/klipper_config'
        target=folder.with_name('My_config')
        folder.rename(target)
        info=target/'extension.json'
        meta=json.loads(info.read_bytes());meta.update(id=old_id,version='0.1.0')
        info.write_text(json.dumps(meta))
        (target/'data/personal.json').write_text('{"keep":true}')
        labels=target/'languages/ru.json'
        local=json.loads(labels.read_bytes());local['personal']='мой текст';labels.write_text(json.dumps(local))
        backup=self.run_activation(root,self.staged(root))
        actual=Inventory(root)
        self.assertNotIn(old_id,actual.paths)
        self.assertEqual(actual.paths[new_id],target)
        self.assertEqual(actual.versions[new_id],self.rows[new_id]['version'])
        self.assertEqual(json.loads((target/'data/personal.json').read_text()),{'keep':True})
        self.assertEqual(json.loads(labels.read_bytes())['personal'],'мой текст')
        self.assertEqual(json.loads((backup/'app/core/modules/klipper_config/My_config/extension.json').read_text())['id'],old_id)
        self.assertFalse(folder.exists())

    def test_split_klipper_backup_card_preserves_existing_storage(self):
        import io
        import zipfile
        from installer.installation.place_runtime import split
        root=self.work/'previous_backup';root.mkdir()
        app=root/'app';app.mkdir()
        with zipfile.ZipFile(fixtures.ROOT/'artifacts/x4-manager-test-kit-0.57.1-dev.zip') as kit:
            with zipfile.ZipFile(io.BytesIO(kit.read('x4.manager-0.57.1-dev.zip'))) as old:
                old.extractall(app)
        split(app)
        old_card=app/'core/modules/macros/klipper_config'
        (old_card/'data/personal.json').write_text('{"keep":true}')
        folder=root/'backups/klipper_config'
        saved=folder/'2027-01-02.10-00-00';saved.mkdir(parents=True)
        (saved/'printer.cfg').write_text('saved config')
        moved=folder/'printer-cfg';moved.mkdir()
        (moved/'printer-20270102_100000.cfg').write_text('automatic backup')
        before=identity(folder)
        self.run_activation(root,self.staged(root))
        actual=Inventory(root)
        old_card=app/'core/modules/klipper_config/klipper_config'
        old_id='x4.extension.klipper-config_files'
        new_id='x4.extension.klipper-config_backup'
        self.assertEqual(actual.versions[old_id],self.rows[old_id]['version'])
        self.assertEqual(actual.versions[new_id],self.rows[new_id]['version'])
        self.assertEqual(actual.paths[old_id],old_card)
        self.assertEqual(actual.paths[new_id],old_card.with_name('klipper_config_backup'))
        self.assertEqual((old_card/'data/personal.json').read_text(),'{"keep":true}')
        self.assertNotIn('klipper-config-backup',(old_card/'init.js').read_text())
        self.assertIn('klipper-config-'+ "'",(actual.paths[new_id]/'init.js').read_text())
        self.assertEqual(identity(folder),before)
        self.assertEqual((saved/'printer.cfg').read_text(),'saved config')
        self.assertEqual((moved/'printer-20270102_100000.cfg').read_text(),'automatic backup')

    def test_rename_macros_module_preserves_cards_preferences_and_storage(self):
        import io
        import zipfile
        from installer.installation.place_runtime import split
        from installer.verification.maintenance_inventory import report, receipt, RECEIPT
        from installer.update.selection import select
        root=self.work/'previous_module';root.mkdir()
        app=root/'app';app.mkdir()
        with zipfile.ZipFile(fixtures.ROOT/'artifacts/x4-manager-test-kit-0.58.0-dev.zip') as kit:
            with zipfile.ZipFile(io.BytesIO(kit.read('x4.manager-0.58.0-dev.zip'))) as old:
                old.extractall(app)
        split(app)
        prior=json.loads((fixtures.ROOT/'releases/history/0.58.0-dev.json').read_text())
        (app/RECEIPT).write_text(json.dumps(receipt(prior)))
        with self.assertRaisesRegex(ValueError,'helper_upgrade_requires_putty'):
            select(root,self.catalog,['x4.module.klipper-config'])
        old=app/'core/modules/macros'
        (old/'data').mkdir(exist_ok=True)
        (old/'data/custom.json').write_text('{"keep":true}')
        labels=old/'languages/ru.json'
        ru=json.loads(labels.read_text());ru['personal']='свой текст';labels.write_text(json.dumps(ru))
        moved=old/'renamed_card';(old/'klipper_config_backup').rename(moved)
        (moved/'data/personal.json').write_text('{"keep":true}')
        saved=root/'backups/klipper_config/printer-cfg'
        saved.mkdir(parents=True)
        (saved/'printer-20270102_100000.cfg').write_text('backup')
        before=identity(saved)
        (root/'data/preferences.json').write_text('{"macros":"keep"}')
        self.run_activation(root,self.staged(root))
        actual=Inventory(root);new=app/'core/modules/klipper_config'
        self.assertNotIn('x4.module.macros',actual.paths)
        self.assertFalse(old.exists())
        self.assertEqual(actual.paths['x4.module.klipper-config'],new)
        self.assertEqual(actual.paths['x4.extension.klipper-config_backup'],new/'renamed_card')
        self.assertEqual((new/'renamed_card/data/personal.json').read_text(),'{"keep":true}')
        self.assertEqual((new/'data/custom.json').read_text(),'{"keep":true}')
        self.assertEqual(json.loads((new/'languages/ru.json').read_text()),{'title':'klipper_config','personal':'свой текст'})
        self.assertEqual(json.loads((new/'languages/en.json').read_text())['title'],'klipper_config')
        self.assertEqual((root/'data/preferences.json').read_text(),'{"macros":"keep"}')
        self.assertEqual(identity(saved),before)
        self.assertEqual((saved/'printer-20270102_100000.cfg').read_text(),'backup')
        observed={row['id']:row for row in report(root,self.catalog,verify=True,online=True)}
        self.assertNotIn('x4.module.macros',observed)
        self.assertEqual(observed['x4.module.klipper-config']['state'],'current')
        self.assertEqual(observed['x4.extension.klipper-config_backup']['parent'],'x4.module.klipper-config')
        result=subprocess.run([sys.executable,'-I','-B','-c',
            "import sys; sys.path.insert(0,sys.argv[1]); import portable as p; from pathlib import Path; mods,items,paths,issues=p.scan(Path(sys.argv[2])); assert not issues,issues; assert mods['macros']['en']=='klipper_config'; assert items['macros-klipper-config-backup']['module']=='macros'",
            str(app/'core'),str(app)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_repair_missing_api_directory(self):
        root=self.installed();shutil.rmtree(root/'api');candidate=self.staged(root)
        self.assertEqual(self.downloads,['x4.api'])
        self.run_activation(root,candidate)
        self.assertTrue((root/'api/start_HTTP_server.py').is_file())

    def test_health_failure_rolls_back(self):
        root=self.installed();old=self.identities(root);service=FakeService(root,True)
        with self.assertRaisesRegex(RuntimeError,'new_manager_unhealthy'):
            self.run_activation(root,self.staged(root),service)
        self.assertEqual(self.identities(root),old);self.assertTrue(service.running)
        self.assertFalse((root/a.JOURNAL).exists())

    def test_print_starts_after_first_exchange(self):
        root=self.installed();old=self.identities(root);service=FakeService(root);printing=[]
        def report(stage,name):
            if stage=='switching':printing.append(name)
        def guard():
            if printing:raise PrintBlocked('printer_printing')
        with self.assertRaises(PrintBlocked):
            self.run_activation(root,self.staged(root),service,guard=guard,report=report)
        self.assertEqual(len(printing),1);self.assertEqual(self.identities(root),old)
        self.assertTrue(service.running);self.assertFalse((root/a.JOURNAL).exists())

    def test_print_blocks_before_any_mutation(self):
        root=self.installed();old=self.identities(root);candidate=self.staged(root);service=FakeService(root)
        def guard():raise PrintBlocked('printer_printing')
        with self.assertRaises(PrintBlocked):self.run_activation(root,candidate,service,guard=guard)
        self.assertEqual(service.calls,[]);self.assertEqual(self.identities(root),old)
        self.assertTrue(candidate.exists())

    def test_power_loss_and_recovery(self):
        root=self.installed();old=self.identities(root);service=FakeService(root);candidate=self.staged(root)
        original=a.transfer
        def interrupted(live,saved):
            original(live,saved);raise SystemExit('simulated_power_loss')
        with patch.object(a,'transfer',interrupted),patch.object(a,'recover',side_effect=SystemExit('power_loss')):
            with self.assertRaises(SystemExit):self.run_activation(root,candidate,service)
        self.assertTrue((root/a.JOURNAL).exists());self.assertNotEqual(self.identities(root),old)
        self.assertFalse(service.running)
        # The real runtime refuses to start while paired code directories are mixed.
        result=self.startup_gate(root)
        self.assertNotEqual(result.returncode,0)
        self.assertIn(b'Incomplete storage switch',result.stderr)
        a.recover(root,service)
        self.assertEqual(self.identities(root),old);self.assertTrue(service.running);self.assertFalse((root/a.JOURNAL).exists())
        result=self.startup_gate(root);self.assertEqual(result.returncode,0,result.stderr)

    def test_reject_extra_candidate_file_without_stopping(self):
        root=self.installed();candidate=self.staged(root);(candidate/'core/extra.py').write_text('unverified')
        service=FakeService(root)
        with self.assertRaisesRegex(ValueError,'candidate_not_verified'):self.run_activation(root,candidate,service)
        self.assertEqual(service.calls,[])

    def test_withdrawn_extension_remains_disabled(self):
        root=self.installed();catalog=copy.deepcopy(self.catalog)
        catalog['components']=[row for row in catalog['components'] if row['id']!='x4.extension.klipper']
        ext=root/'app/core/modules/system/klipper'
        (ext/'data').mkdir(exist_ok=True);(ext/'data/keep').write_text('value')
        self.run_activation(root,self.staged(root,catalog),catalog=catalog)
        self.assertTrue(json.loads((ext/'extension.json').read_bytes())['disabled'])
        self.assertEqual((ext/'data/keep').read_text(),'value')

    def test_unrecognized_inode_blocks_automatic_recovery(self):
        root=self.installed();candidate=self.staged(root);service=FakeService(root)
        original=a.transfer
        def interrupted(live,saved):
            original(live,saved);raise SystemExit('simulated_power_loss')
        with patch.object(a,'transfer',interrupted),patch.object(a,'recover',side_effect=SystemExit):
            with self.assertRaises(SystemExit):self.run_activation(root,candidate,service)
        (root/'api').rename(root/'api.external');(root/'api').mkdir()
        old=self.identities(root)
        with self.assertRaisesRegex(a.RecoveryRequired,'switch_identity_mismatch'):
            a.recover(root,service)
        self.assertEqual(self.identities(root),old);self.assertTrue((root/a.JOURNAL).exists())

    def test_personal_symlink_is_not_followed(self):
        root=self.installed();candidate=self.staged(root);service=FakeService(root)
        external=self.work/'external';external.write_text('leave untouched')
        (root/'app/core/modules/system/klipper/link').symlink_to(external)
        with self.assertRaisesRegex(ValueError,'unsafe_file'):self.run_activation(root,candidate,service)
        self.assertEqual(service.calls,[]);self.assertEqual(external.read_text(),'leave untouched')

    def test_log_write_failure_cannot_prevent_rollback(self):
        root=self.installed();old=self.identities(root);service=FakeService(root)
        def report(stage,name):
            if stage in ('switching','rollback','rolled_back'):raise OSError('disk_full')
        with self.assertRaises(OSError):
            self.run_activation(root,self.staged(root),service,report=report)
        self.assertEqual(self.identities(root),old);self.assertTrue(service.running)
        self.assertFalse((root/a.JOURNAL).exists())
