"""Regression tests for the one-time updater retirement, without real services."""
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from installer.recovery.activation import activate
from installer.bootstrap.bootstrap_entry import server_online
from installer.installation.candidate import assemble
from installer.verification.local_inventory import Inventory
from installer.recovery.fs_ops import identity
import test_online_update_foundation as fixtures
from installer.installation.place_runtime import split
from test_online_update_activation import FakeService

ROOT=Path(__file__).resolve().parents[1]


class Merge(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download

    def legacy(self,mode):
        root=self.work/'previous';root.mkdir()
        app=root/'app';app.mkdir()
        with zipfile.ZipFile(ROOT/'artifacts/x4-manager-test-kit-0.48.5-dev.zip') as kit:
            with zipfile.ZipFile(io.BytesIO(kit.read('x4.manager-0.48.5-dev.zip'))) as old:
                old.extractall(app)
        split(app)
        (root/'updater/.server-mode').write_text(mode)
        (root/'download/keep.zip').write_bytes(b'user archive')
        (root/'temp/keep').write_bytes(b'temporary data')
        (root/'backups/components/keep').write_bytes(b'old backup')
        return root

    def candidate(self,root):
        target=root/'temp/candidate-test'
        def download(row,path,online,guard):
            self.assertIn(root/'download',path.parents)
            return self.download(row,path,online,guard)
        assemble(self.catalog,Inventory(root),target,lambda:True,lambda:None,download,download_dir=root/'download')
        return target

    def test_old_code_moves_to_backup_and_new_mode_survives(self):
        root=self.legacy('online')
        self.assertTrue(server_online(root))
        ids={n:identity(root/n) for n in ('temp','download','backups/components','updater')}
        target=self.candidate(root)
        slot=activate(root,target,self.catalog,FakeService(root),lambda:True,lambda:None)
        self.assertFalse((root/'updater').exists())
        self.assertTrue((root/'installer/update/components.py').is_file())
        self.assertTrue((root/'installer/backup/user_backup.py').is_file())
        self.assertTrue((root/'installer/recovery/printer_recovery.py').is_file())
        self.assertTrue((root/'uninstaller/uninstaller.json').is_file())
        self.assertEqual((root/'installer/.server-mode').read_text(),'online')
        self.assertTrue(server_online(root))
        self.assertEqual(identity(slot/'updater'),ids['updater'])
        for n in ('download','temp','backups/components'):self.assertEqual(identity(root/n),ids[n])
        self.assertEqual((root/'download/keep.zip').read_bytes(),b'user archive')
        self.assertEqual((root/'backups/components/keep').read_bytes(),b'old backup')
        self.assertEqual((root/'temp/keep').read_bytes(),b'temporary data')

    def test_old_updater_returned_after_failure(self):
        root=self.legacy('online');before=identity(root/'updater')
        with self.assertRaises(RuntimeError):
            activate(root,self.candidate(root),self.catalog,FakeService(root,True),lambda:True,lambda:None)
        self.assertEqual(identity(root/'updater'),before)
        self.assertEqual((root/'updater/.server-mode').read_text(),'online')

    def test_legacy_offline_is_not_changed(self):
        root=self.legacy('offline')
        self.assertFalse(server_online(root))
        self.assertEqual((root/'updater/.server-mode').read_text(),'offline')
