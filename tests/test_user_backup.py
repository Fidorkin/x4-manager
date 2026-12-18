"""Focused local backup checks; no physical printer calls."""
import fcntl
from pathlib import Path
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_switch
import unittest
from installer import activate as a
from installer.build import registry as p
from place_runtime import split
from uninstaller import remove_runtime
import user_backup as b


class UserBackup(unittest.TestCase):
    def setUp(self):
        fixture=test_switch.Switch()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.app,self.root,self.service,self.prepare=fixture.app,fixture.root,fixture.service,fixture.prepare

    def test_backup_scope_and_cleanup(self):
        split(self.app)
        (p.storage(self.app,'data')/'shared.txt').write_text('private')
        ext=self.app/'core/modules/system/klipper'
        (ext/'data/personal').write_text('extension data')
        (ext/'data/empty').mkdir()
        p.write(ext/'extension.json',dict(p.read(ext/'extension.json'),disabled=True))
        deleted=self.app/'core/modules/system/linux'
        (deleted/'data/personal').write_text('trash data')
        token=a.c.action(self.app,'trash',str(deleted.relative_to(self.app)))
        saved=Path(b.create(self.app)['path'])
        self.assertEqual(saved.parent,self.root/'backups/user')
        self.assertEqual(saved.stat().st_mode&0o777,0o600)
        with zipfile.ZipFile(saved) as z:
            self.assertEqual(z.read('shared/shared.txt'),b'private')
            self.assertEqual(z.read('components/x4.extension.klipper/personal'),b'extension data')
            self.assertEqual(z.read('trash/'+token+'/personal'),b'trash data')
            self.assertIn('components/x4.extension.klipper/empty/',z.namelist())
            self.assertFalse(any(name.endswith(('card.html','client.js','printer.cfg')) for name in z.namelist()))
        self.assertEqual(b.verify(saved)['files'],3)
        a.activate(self.root,self.service,self.prepare)
        self.assertTrue(saved.exists())
        (saved.parent/'notes.txt').write_text('not a Manager archive')
        remove_runtime.remove(self.root,'backups')
        self.assertFalse(saved.exists())
        self.assertTrue((saved.parent/'notes.txt').is_file())
        self.assertEqual((self.root/'data/shared.txt').read_text(),'private')

    def test_reject_file_link_and_lock(self):
        split(self.app)
        outside=self.root/'outside'
        outside.write_text('private outside scope')
        link=p.storage(self.app,'data')/'link'
        link.symlink_to(outside)
        with self.assertRaises(ValueError):
            b.create(self.app)
        link.unlink()
        with (p.storage(self.app,'temp')/'.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                b.create(self.app)
        self.assertFalse((self.root/'backups/user').exists())

    def test_reject_tampered_content(self):
        split(self.app)
        (p.storage(self.app,'data')/'test.txt').write_text('original')
        path=Path(b.create(self.app)['path'])
        bad=self.root/'tampered.zip'
        with zipfile.ZipFile(path) as src,zipfile.ZipFile(bad,'w') as dst:
            for info in src.infolist():
                dst.writestr(info,b'changed!' if info.filename=='shared/test.txt' else src.read(info))
        with self.assertRaisesRegex(ValueError,'checksum'):
            b.verify(bad)
