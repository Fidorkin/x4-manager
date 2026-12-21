from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer import activate as a
from installer.build import build,registry as p


class Service:
    def __init__(self):
        self.running=True
        self.fail=False

    def control(self,verb):
        self.running=verb=='start'

    def verify(self,app):
        if not self.running or (self.fail and (app/'new').exists()):
            raise RuntimeError('Failed health check')


class Switch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.app=self.root/'app'
        build(self.app)
        self.service=Service()
        self.original=a.identity(self.app)
        mock=patch.object(a.c,'idle')
        self.idle=mock.start()
        self.addCleanup(mock.stop)

    def prepare(self,new,old):
        self.assertFalse(self.service.running)
        build(new,old)
        (new/'new').touch()

    def test_relocated_base_installer_imports(self):
        from installer.installation.place_runtime import split
        split(self.app)
        installer=self.root/'installer/legacy'
        for name in ('manager_installer_cli.py','install_preflight.py','installer_decision.py',
                     'installer_lifecycle.py','bundle_validator.py','compatibility.py',
                     'compatibility_matrix.json','ownership_manifest.py','test_install_executor.py'):
            self.assertTrue((installer/name).is_file())
            self.assertFalse((self.app/'core'/name).exists())
        subprocess.run([sys.executable,'-B','-c',"""
import runtime_paths, home_install, host_report, manager_installer_cli, installer_decision, installer_lifecycle, compatibility, ownership_manifest, test_install_executor
from pathlib import Path
assert Path(manager_installer_cli.__file__).parent==runtime_paths.INSTALLER/'legacy'
assert compatibility.MATRIX_FILE.is_file()
assert installer_decision.BUILD_INFO_PATH.is_file()
assert installer_lifecycle.UNIT_TEMPLATE.is_file() and installer_lifecycle.PROXY_TEMPLATE.is_file()
assert home_install.SERVICE_UNIT and callable(test_install_executor._rename_directory_noreplace)
"""],cwd=str(self.app/'core'),check=True)

    def test_metadata_old_and_new_paths(self):
        from installer.installation.place_runtime import split
        from installer.build_tools.layout_runtime import write_service_manifest
        first=self.app/'installer/build_info.json'
        legacy=self.app/'core/build_info.json'
        self.assertEqual(p.release_file(self.app,'build_info.json'),first)
        shutil.copyfile(str(first),str(legacy))
        with self.assertRaisesRegex(ValueError,'Two build'):
            p.release_file(self.app,'build_info.json')
        first.unlink()
        self.assertEqual(p.release_file(self.app,'build_info.json'),legacy)
        write_service_manifest(self.app)
        split(self.app)
        a.switch_runtime.validate(self.app)
        slot=a.activate(self.root,self.service,self.prepare)
        self.assertEqual(p.release_file(slot,'build_info.json'),slot/'core/build_info.json')
        self.assertEqual(p.release_file(self.app,'build_info.json'),self.root/'installer/build_info.json')
        (self.app/'core/factory.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'wrong metadata location'):
            p.release_file(self.app,'factory.json')

    def test_split_runtime_rollback(self):
        from installer.installation.place_runtime import split
        split(self.app)
        before={name:a.identity(self.root/name) for name in ('app','adapter','api','printer_data','installer','uninstaller','data','logs','temp','trash','backups/components')}
        self.service.fail=True
        with self.assertRaises(RuntimeError):
            a.activate(self.root,self.service,self.prepare)
        for name,value in before.items():
            self.assertEqual(a.identity(self.root/name),value)
        self.assertFalse((self.root/a.PENDING).exists())

    def test_legacy_split_keeps_diagnostics_inside_app(self):
        from installer.installation.place_runtime import LEGACY, split, placed
        split(self.app,LEGACY)
        old=self.app/'core/printer_data_files.json'
        old.unlink()
        shutil.rmtree(str(self.app/'printer_data'))
        a.activate(self.root,self.service,self.prepare)
        self.assertEqual(placed(self.app),LEGACY)
        self.assertTrue((self.app/'printer_data/printer_data.py').is_file())
        self.assertFalse((self.root/'printer_data').exists())

    def test_diagnostic_changes_prevent_switch(self):
        from installer.installation.place_runtime import split
        split(self.app)
        updated=self.root/'printer_data/printer_data.py'
        original=updated.read_bytes()
        updated.write_bytes(original+b'\n# local change\n')
        with self.assertRaisesRegex(ValueError,'diagnostic files'):
            a.switch_runtime.validate(self.app)
        self.assertEqual(updated.read_bytes(),original+b'\n# local change\n')

    def test_previous_diagnostic_layout_keeps_services_inside_app(self):
        from installer.installation.place_runtime import DIAGNOSTIC_LAYOUT, split, placed
        split(self.app,DIAGNOSTIC_LAYOUT)
        (self.app/'core/service_files.json').unlink()
        a.activate(self.root,self.service,self.prepare)
        self.assertEqual(placed(self.app),DIAGNOSTIC_LAYOUT)
        for name in ('installer','uninstaller'):
            self.assertTrue((self.app/name).is_dir())
            self.assertFalse((self.root/name).exists())

    def test_changed_service_file_prevents_switch(self):
        from installer.installation.place_runtime import split
        split(self.app)
        updated=self.root/'installer/update/components.py'
        original=updated.read_bytes()
        updated.write_bytes(original+b'\n# local change\n')
        with self.assertRaisesRegex(ValueError,'service files'):
            a.switch_runtime.validate(self.app)
        self.assertEqual(updated.read_bytes(),original+b'\n# local change\n')

    def test_previous_service_layout_retains_old_state_paths(self):
        from installer.installation.place_runtime import DIRECTORIES,split
        split(self.app,DIRECTORIES,relocate_state=False)
        p.set_online(self.app,True)
        p.write(p.state_file(self.app,'.uninstall-client'),{'address':'192.168.1.2'})
        a.activate(self.root,self.service,self.prepare)
        self.assertFalse(p.state_layout(self.app))
        self.assertTrue(p.server_online(self.app))
        self.assertEqual(p.read(self.app/'.uninstall-client')['address'],'192.168.1.2')
        self.assertFalse((self.root/'uninstaller/.uninstall-client').exists())

    def test_split_state_survives_switch(self):
        from installer.installation.place_runtime import split
        split(self.app)
        p.write(p.state_file(self.app,'.uninstall-client'),{'address':'192.168.1.7'})
        p.set_online(self.app,True)
        a.activate(self.root,self.service,self.prepare)
        self.assertTrue(p.state_layout(self.app))
        self.assertTrue(p.server_online(self.app))
        self.assertEqual(p.read(self.root/'uninstaller/.uninstall-client')['address'],'192.168.1.7')
        self.assertFalse((self.app/'.uninstall-client').exists())

    def test_server_state_link_is_not_followed(self):
        from installer.installation.place_runtime import split
        split(self.app)
        path=p.state_file(self.app,'.server-mode')
        path.unlink()
        target=self.root/'user-file'
        target.write_text('online')
        path.symlink_to(target)
        self.assertFalse(p.server_online(self.app))
        with self.assertRaises(ValueError):
            p.set_online(self.app,False)
        self.assertEqual(target.read_text(),'online')

    def test_split_storage_survives_switch(self):
        from installer.installation.place_runtime import split
        split(self.app)
        for name in ('data','logs','trash','backups'):
            (p.storage(self.app,name)/'personal').write_text(name)
        (p.storage(self.app,'temp')/'temporary').write_text('not migrated')
        a.activate(self.root,self.service,self.prepare)
        for name in ('data','logs','trash','backups'):
            self.assertEqual((p.storage(self.app,name)/'personal').read_text(),name)
        self.assertFalse((p.storage(self.app,'temp')/'temporary').exists())

    def test_versioned_snapshot_and_download_survive_switch(self):
        from installer.installation.place_runtime import split
        split(self.app)
        version=p.read(p.release_file(self.app,'build_info.json'))['installer_version']
        download=p.download_dir(self.app)
        (download/'saved.zip').write_bytes(b'local archive')
        before=a.identity(download)
        slot=a.activate(self.root,self.service,self.prepare)
        self.assertEqual(slot.parent.parent.parent,self.root/'backups/app')
        self.assertEqual(slot.parent.parent.name,version)
        self.assertEqual(a.identity(download),before)
        self.assertEqual((download/'saved.zip').read_bytes(),b'local archive')
        self.assertFalse((slot.parent/'download').exists())
        self.assertTrue(p.download_layout(self.app))

    def test_independent_download_and_snapshot_cleanup(self):
        from installer.installation.place_runtime import split
        from uninstaller import remove_runtime
        from installer.update import catalog
        split(self.app)
        download=p.download_dir(self.app)
        (download/'keep.zip').write_bytes(b'local archive')
        with catalog.download_workspace(self.app) as tmp:
            self.assertEqual(tmp.parent,download)
            with self.assertRaises(BlockingIOError):
                remove_runtime.remove(self.root,'downloads')
        self.assertFalse(tmp.exists())
        slot=a.activate(self.root,self.service,self.prepare)
        (self.root/'data/personal').write_text('kept')
        remove_runtime.remove(self.root,'backups')
        self.assertFalse(slot.exists())
        self.assertTrue((download/'keep.zip').is_file())
        remove_runtime.remove(self.root,'downloads')
        self.assertFalse(any(download.iterdir()))
        self.assertEqual((self.root/'data/personal').read_text(),'kept')
        self.assertTrue((self.root/'backups/components').is_dir())

    def test_previous_storage_layout_keeps_flat_snapshots(self):
        from installer.installation.place_runtime import split, STORAGE_LAYOUT
        split(self.app,STORAGE_LAYOUT,downloads=False)
        slot=a.activate(self.root,self.service,self.prepare)
        self.assertEqual(slot.parent.parent,self.root/'backups')
        self.assertFalse(p.download_layout(self.app))
        self.assertFalse((self.root/'download').exists())

    def test_versioned_snapshot_power_loss(self):
        from installer.installation.place_runtime import split
        split(self.app)
        before=a.identity(self.app)
        self.service.fail=True
        with patch.object(a,'recover',side_effect=RuntimeError('interrupted')):
            with self.assertRaisesRegex(RuntimeError,'interrupted'):
                a.activate(self.root,self.service,self.prepare)
        record=p.read(self.root/a.PENDING)
        self.assertIn('backup_version',record)
        a.recover(self.root,self.service)
        self.assertEqual(a.identity(self.app),before)
        self.assertFalse((self.root/a.PENDING).exists())

    def test_previous_state_layout_keeps_stores_in_app(self):
        from installer.installation.place_runtime import DIRECTORIES,split
        split(self.app,DIRECTORIES)
        (self.app/'data/personal').write_text('kept')
        a.activate(self.root,self.service,self.prepare)
        self.assertFalse(p.external_storage(self.app))
        self.assertEqual((self.app/'data/personal').read_text(),'kept')

    def test_backup(self):
        folder=self.app/'core/modules/system/klipper'
        folder.rename(self.app/'core/modules/equipment/Renamed')
        (self.app/'core/modules/Settings/releases.js').unlink()
        (self.app/'core/modules/equipment/Renamed/data/user').write_text('kept')
        slot=a.activate(self.root,self.service,self.prepare)
        self.assertEqual(a.identity(slot),self.original)
        self.assertTrue((self.app/'core/modules/Settings/releases.js').exists())
        self.assertEqual((self.app/'core/modules/equipment/Renamed/data/user').read_text(),'kept')
        self.assertFalse((self.root/a.PENDING).exists())

    def test_unhealthy(self):
        self.service.fail=True
        with self.assertRaises(RuntimeError):
            a.activate(self.root,self.service,self.prepare)
        self.assertEqual(a.identity(self.app),self.original)
        self.assertTrue(self.service.running)
        self.assertFalse((self.root/a.PENDING).exists())

    def test_busy_before_exchange(self):
        self.idle.side_effect=[None,RuntimeError('busy')]
        with self.assertRaisesRegex(RuntimeError,'busy'):
            a.activate(self.root,self.service,self.prepare)
        self.assertTrue(self.service.running)
        self.assertEqual(a.identity(self.app),self.original)

    def test_edited_asset(self):
        file=self.app/'core/modules/system/klipper/card.html'
        file.write_text('custom')
        with self.assertRaisesRegex(ValueError,'local renderer'):
            a.activate(self.root,self.service,self.prepare)
        self.assertTrue(self.service.running)
        self.assertEqual(file.read_text(),'custom')

    def test_power_loss(self):
        self.service.fail=True
        with patch.object(a,'recover',side_effect=RuntimeError('interrupted')):
            with self.assertRaisesRegex(RuntimeError,'interrupted'):
                a.activate(self.root,self.service,self.prepare)
        self.assertNotEqual(a.identity(self.app),self.original)
        with self.assertRaisesRegex(RuntimeError,'Pending'):
            a.activate(self.root,self.service,self.prepare)
        a.recover(self.root,self.service)
        self.assertEqual(a.identity(self.app),self.original)
        self.assertFalse((self.root/a.PENDING).exists())

    def test_check_does_not_change_live_app(self):
        source=self.root/'kit'
        build(source)
        def snapshot():
            return {f.relative_to(self.app):f.stat().st_mtime_ns for f in self.app.rglob('*')}
        before=snapshot()
        result=a.preflight(self.root,self.service,source)
        self.assertEqual(result['port'],8088)
        self.assertTrue(result['printer_idle'])
        self.assertTrue(self.service.running)
        self.assertEqual(snapshot(),before)
        self.assertFalse((self.root/'backups').exists())
        self.assertFalse((self.root/a.PENDING).exists())

    def test_check_rejects_missing_file(self):
        source=self.root/'kit'
        build(source)
        (source/'core/web/app.js').unlink()
        with self.assertRaisesRegex(ValueError,'app.js'):
            a.preflight(self.root,self.service,source)
        self.assertTrue(self.service.running)

    def test_check_rejects_symlink_backup(self):
        source=self.root/'kit'
        build(source)
        (self.root/'backups').symlink_to(self.app)
        with self.assertRaises(ValueError):
            a.preflight(self.root,self.service,source)
        self.assertTrue(self.service.running)
