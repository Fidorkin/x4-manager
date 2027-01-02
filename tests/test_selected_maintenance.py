"""Selected operations run against fixture trees, with no network or printer."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_online_update_foundation as fixtures
import test_online_update_activation as activation
from test_online_update_activation import FakeService
from installer.verification.maintenance_inventory import report, receipt, RECEIPT
from installer.state.operation_state import atomic_json
from installer.update.selection import select
from installer.update.selected_activation import apply
from installer.recovery.activation import JOURNAL

class Selected(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download
    fresh=fixtures.Release.fresh
    installed=activation.Activation.installed
    identities=activation.Activation.identities

    def setup_tree(self):
        root=self.installed()
        atomic_json(root/'app'/RECEIPT,receipt(self.catalog))
        return root

    def test_disabled_module_and_extensions_are_not_hashed(self):
        root=self.setup_tree()
        mod=root/'app/core/modules/equipment/module.json'
        data=json.loads(mod.read_text());data['disabled']=True;mod.write_text(json.dumps(data))
        from installer.verification.local_inventory import Inventory
        original=Inventory.matches
        def checked(self,row,*args):
            selftest.assertNotIn(row['id'],{'x4.module.equipment','x4.extension.emmc','x4.extension.screen','x4.extension.sensors'})
            return original(self,row,*args)
        selftest=self
        with patch.object(Inventory,'matches',checked):
            r={x['id']:x for x in report(root,self.catalog,verify=True,online=True)}
        self.assertEqual(r['x4.module.equipment']['state'],'disabled')
        self.assertEqual(r['x4.extension.emmc']['state'],'disabled')
        self.assertIsNone(r['x4.extension.emmc']['available'])

    def test_selected_repair_leaves_other_disabled_files_unchanged(self):
        root=self.setup_tree()
        api=root/'api/start_HTTP_server.py';api.write_text('broken')
        ext=root/'app/core/modules/system/firmware'
        manifest=ext/'extension.json';data=json.loads(manifest.read_text());data['disabled']=True;manifest.write_text(json.dumps(data))
        damaged=ext/'card.html';damaged.write_text('disabled and damaged')
        original=manifest.read_bytes();saved=damaged.read_bytes()
        ids,aliases,previous=select(root,self.catalog,['x4.api'])
        self.assertEqual(ids,['x4.api'])
        service=FakeService(root)
        apply(root,self.catalog,ids,aliases,previous,service,lambda:True,lambda:None,download=self.download)
        self.assertEqual(self.downloads,['x4.api'])
        self.assertEqual(manifest.read_bytes(),original)
        self.assertEqual(damaged.read_bytes(),saved)
        self.assertNotEqual(api.read_text(),'broken')
        self.assertEqual(service.calls,['stop','start'])
        self.assertFalse((root/JOURNAL).exists())

    def test_printer_detection_only_download_and_activation(self):
        import shutil
        from installer.verification import manifest as m
        from installer.verification.local_inventory import Inventory, file_hash
        from installer.build_tools.publish_printer_detection import publish
        from api.printer_profiles.rule_table import read, UID
        root=self.setup_tree()
        inv=Inventory(root)
        original={uid:{name:file_hash(inv.path(row,name)) for name in row['files']}
                  for uid,row in m.validate(self.catalog).items() if uid!=UID}
        selected=root/'data/printer_selection.json'
        selected.write_text('{"manufacturer":"artillery","model":"x4-pro"}')
        publication=self.work/'publication'
        publication.mkdir()
        shutil.copytree(root/'app/printer_detection', publication/'printer_detection')
        releases=publication/'releases';releases.mkdir()
        (releases/'packages').mkdir();(releases/'history').mkdir()
        (releases/'current_v2.json').write_text(json.dumps(self.catalog))
        table=read(publication/'printer_detection')
        previous_rules=table['models']['x4-pro']
        new_rules=[{'id':'x_max','mode':'additional','value':{'min':0,'max':500,'exclusive_min':False}}]
        table['models']['x4-pro']=[] if previous_rules==new_rules else new_rules
        new_version=publish(publication,table,m.validate(self.catalog)[UID]['version'])
        target=m.parse((releases/'current_v2.json').read_bytes())
        order,aliases,previous=select(root,target,[UID])
        self.assertEqual(order,[UID])
        def download(row,dest,online,guard):
            self.downloads.append(row['id'])
            self.assertTrue(online());guard()
            shutil.copyfile(releases/'packages'/m.artifact_name(row['id'],row['version'],row['sha256']),dest)
        apply(root,target,order,aliases,previous,FakeService(root),lambda:True,lambda:None,download=download)
        self.assertEqual(self.downloads,[UID])
        self.assertEqual(read(root/'app/printer_detection'),table)
        self.assertEqual(json.loads(selected.read_text())['model'],'x4-pro')
        inv=Inventory(root)
        self.assertEqual(original,{uid:{name:file_hash(inv.path(row,name)) for name in row['files']}
                        for uid,row in m.validate(target).items() if uid!=UID})
        after={row['id']:row for row in report(root,target,verify=True,online=True)}
        self.assertEqual(after[UID]['installed'],new_version)
        self.assertEqual(after[UID]['state'],'current')

    def test_selected_failure_rolls_back(self):
        root=self.setup_tree();api=root/'api/start_HTTP_server.py';api.write_text('broken')
        ids,aliases,previous=select(root,self.catalog,['x4.api'])
        old=self.identities(root)
        with self.assertRaises(RuntimeError):
            apply(root,self.catalog,ids,aliases,previous,FakeService(root,True),lambda:True,lambda:None,download=self.download)
        self.assertEqual(api.read_text(),'broken');self.assertEqual(self.identities(root),old)
        self.assertFalse((root/JOURNAL).exists())

    def test_cannot_select_disabled_or_current(self):
        root=self.setup_tree()
        for uid in ('x4.core','x4.extension.emmc'):
            with self.assertRaises(ValueError):select(root,self.catalog,[uid])

    def test_selected_repairs_missing_api_directory(self):
        import shutil
        root=self.setup_tree();shutil.rmtree(root/'api')
        ids,aliases,previous=select(root,self.catalog,['x4.api'])
        self.assertEqual(ids,['x4.api'])
        apply(root,self.catalog,ids,aliases,previous,FakeService(root),lambda:True,lambda:None,download=self.download)
        self.assertTrue((root/'api/start_HTTP_server.py').is_file())
        self.assertEqual(self.downloads,['x4.api'])

    def test_toggle_module_round_trip_keeps_verified_bytes(self):
        import sys
        from types import ModuleType
        rt=ModuleType('runtime_paths');rt.ROOT=self.work
        ps=ModuleType('update_recovery.online_print_state');ps.print_state=lambda:'idle'
        with patch.dict(sys.modules,{'runtime_paths':rt,'update_recovery.online_print_state':ps}):
            from installer.update.http_api import toggle
        root=self.setup_tree();path=root/'app/core/modules/equipment/module.json';old=path.read_bytes()
        toggle(root,'x4.module.equipment',False,lambda:'idle')
        r={x['id']:x for x in report(root,self.catalog,verify=True,online=True)}
        self.assertEqual(r['x4.module.equipment']['state'],'disabled')
        self.assertEqual(r['x4.extension.emmc']['state'],'disabled')
        toggle(root,'x4.module.equipment',True,lambda:'idle')
        self.assertEqual(path.read_bytes(),old)
        self.assertEqual({x['id']:x for x in report(root,self.catalog,verify=True,online=True)}['x4.module.equipment']['state'],'current')

    def maintenance_api(self):
        import sys
        from types import ModuleType
        rt=ModuleType('runtime_paths');rt.ROOT=self.work
        ps=ModuleType('update_recovery.online_print_state');ps.print_state=lambda:'idle'
        with patch.dict(sys.modules,{'runtime_paths':rt,'update_recovery.online_print_state':ps}):
            from installer.update import http_api
        return http_api

    def test_protected_printer_and_development_rows(self):
        root=self.setup_tree();api=self.maintenance_api()
        printer=root/'app/core/modules/Home/printer/extension.json'
        old=printer.read_bytes()
        with self.assertRaises(ValueError):api.toggle(root,'x4.extension.printer',False,lambda:'idle')
        self.assertEqual(printer.read_bytes(),old)
        draft=root/'app/core/modules/equipment/draft';draft.mkdir()
        atomic_json(draft/'extension.json',{'id':'x4.extension.draft','version':'0.1.0-dev','development':True,'disabled':True})
        for online in (False,True):
            rows={r['id']:r for r in report(root,self.catalog,verify=True,online=online)}
            self.assertTrue(rows['x4.extension.printer']['protected'])
            self.assertEqual(rows['x4.extension.draft']['state'],'development')
            self.assertFalse(rows['x4.extension.draft']['enabled'])
            self.assertIsNone(rows['x4.extension.draft']['available'])
        with self.assertRaises(ValueError):api.toggle(root,'x4.extension.draft',True,lambda:'idle')

    def test_retired_and_draft_cards_are_packaged_but_not_active(self):
        from installer.verification.maintenance_inventory import report
        from installer.build import registry
        root=self.setup_tree();api=self.maintenance_api()
        rows={row['id']:row for row in report(root,self.catalog,verify=True,online=True)}
        for uid,state in [('x4.extension.work-mode','withdrawn'),('x4.extension.interface-transfer','development')]:
            self.assertEqual(rows[uid]['state'],state)
            self.assertFalse(rows[uid]['enabled'])
            self.assertIsNone(rows[uid]['integrity'])
            self.assertIsNone(rows[uid]['available'])
            self.assertNotIn(uid,registry.scan(root/'app')[2])
            self.assertIn(uid,registry.scan(root/'app',include_inactive=True)[2])
            with self.assertRaises(ValueError):api.toggle(root,uid,True,lambda:'idle')

    def test_legacy_python_disabled_metadata_can_be_enabled_only_if_verified(self):
        root=self.setup_tree();api=self.maintenance_api()
        path=root/'app/core/modules/system/python/extension.json';old=path.read_bytes()
        data=json.loads(old);data['disabled']=True
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2))
        api.toggle(root,'x4.extension.python',True,lambda:'idle')
        self.assertEqual(path.read_bytes(),old)
        api.toggle(root,'x4.extension.python',False,lambda:'idle')
        with self.assertRaises(ValueError):api.toggle(root,'x4.extension.python',True,lambda:'printing')
        self.assertTrue(json.loads(path.read_text())['disabled'])

    def test_toggle_refuses_pending_switch_under_lock(self):
        from contextlib import contextmanager
        root=self.setup_tree();api=self.maintenance_api()
        path=root/'app/core/modules/equipment/module.json';before=path.read_bytes()
        lock=api.exclusive
        @contextmanager
        def interrupted_worker(workspace):
            with lock(workspace):
                # Simulate the worker releasing its lock with an unfinished
                # switch after the HTTP layer's initial no-journal check.
                atomic_json(root/JOURNAL,{'operation':'unfinished'})
                yield
        with patch.object(api,'exclusive',interrupted_worker):
            with self.assertRaisesRegex(ValueError,'pending_switch_recovery_required'):
                api.toggle(root,'x4.module.equipment',False,lambda:'idle')
        self.assertEqual(path.read_bytes(),before)
        self.assertTrue((root/JOURNAL).exists())

    def test_toggle_refuses_even_dangling_switch_journal(self):
        root=self.setup_tree();api=self.maintenance_api()
        path=root/'app/core/modules/system/python/extension.json';before=path.read_bytes()
        journal=root/JOURNAL;journal.symlink_to(root/'missing')
        with self.assertRaisesRegex(ValueError,'pending_switch_recovery_required'):
            api.toggle(root,'x4.extension.python',False,lambda:'idle')
        self.assertEqual(path.read_bytes(),before)
        self.assertTrue(journal.is_symlink())

    def test_clear_only_operation_display_log(self):
        from installer.state.operation_state import State
        root=self.setup_tree();api=self.maintenance_api()
        state=State(root);state.update('check','completed')
        previous=state.folder/'operations.previous.jsonl';previous.write_text('old')
        before=state.path.read_bytes()
        api.clear_logs(root)
        self.assertEqual(state.path.read_bytes(),before)
        self.assertFalse(previous.exists())
        self.assertEqual([r['phase'] for r in api.logs(root)],['log_cleared'])
        self.assertTrue(api.logs(root)[0]['at'])

    def test_selected_version_upgrade_does_not_upgrade_installer(self):
        import copy
        from zipfile import ZipFile
        from installer.verification import manifest as m
        from installer.verification.maintenance_inventory import installed
        from installer.build_tools.release_builder import packed
        root=self.setup_tree();target=copy.deepcopy(self.catalog)
        major,minor,patch=map(int,self.catalog['release'].split('-')[0].split('.'))
        target['release']=f'{major}.{minor}.{patch+1}-dev'
        rows={r['id']:r for r in target['components']};uid='x4.extension.emmc';row=rows[uid]
        # Only metadata changes; renderer continues to match the verified API.
        with ZipFile(self.release/'packages'/m.artifact_name(uid,row['version'],row['sha256'])) as archive:
            files={name:archive.read(name) for name in archive.namelist()}
        meta=json.loads(files['extension.json']);meta['version']='0.99.0-dev';files['extension.json']=json.dumps(meta).encode()
        history=json.loads(files['history.json']);history.insert(0,dict(version=meta['version'],date='2026-12-27',notes={'ru':'Тест','en':'Test'}));files['history.json']=json.dumps(history).encode()
        row.update(packed(self.release/'packages',uid,meta['version'],files));rows['x4.installer']['version']=target['release']
        old_installer=(root/'installer/build_info.json').read_bytes()
        order,aliases,previous=select(root,target,[uid]);self.assertEqual(order,[uid]);apply(root,target,order,aliases,previous,FakeService(root),lambda:True,lambda:None,download=self.download)
        self.assertEqual(self.downloads,[uid]);self.assertEqual((root/'installer/build_info.json').read_bytes(),old_installer)
        _,recorded=installed(root);self.assertEqual(recorded[uid]['version'],meta['version']);self.assertEqual(recorded['x4.installer']['version'],self.catalog['release'])
        observed={r['id']:r for r in report(root,target,verify=True,online=True)}
        self.assertEqual(observed[uid]['state'],'current');self.assertEqual(observed['x4.installer']['state'],'update')
