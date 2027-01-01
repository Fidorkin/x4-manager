"""Regression coverage for retry-safe system links in an isolated workspace."""
import os
from pathlib import Path
import tempfile
import unittest

from uninstaller import system_links


class SystemLinks(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.link = self.root/'Link'

    def test_repeated_and_partial_create(self):
        self.link.mkdir(mode=0o700)
        targets = ('/etc/x4/a', '/etc/x4/b')
        system_links.create(self.root, targets[:1])
        first = self.link/'etc/x4/a'
        inode = first.lstat().st_ino
        system_links.create(self.root, targets)
        system_links.create(self.root, targets)
        self.assertEqual(first.lstat().st_ino, inode)
        self.assertEqual(os.readlink(first), targets[0])
        self.assertEqual(os.readlink(self.link/'etc/x4/b'), targets[1])
        self.assertEqual(self.link.stat().st_mode & 0o777, 0o700)

    def test_conflict_preserves_user_entries_and_existing_links(self):
        system_links.create(self.root, ('/etc/x4/a',))
        conflict = self.link/'etc/x4/c'
        for kind in ('file', 'directory', 'symlink'):
            with self.subTest(kind=kind):
                if kind == 'file':
                    conflict.write_text('user data')
                elif kind == 'directory':
                    conflict.mkdir()
                    (conflict/'data').write_text('user data')
                else:
                    conflict.symlink_to('/other/user/file')
                with self.assertRaises(FileExistsError):
                    system_links.create(self.root, ('/etc/x4/a', '/etc/x4/b', '/etc/x4/c'))
                self.assertEqual(os.readlink(self.link/'etc/x4/a'), '/etc/x4/a')
                self.assertFalse((self.link/'etc/x4/b').is_symlink())
                if kind == 'file':
                    self.assertEqual(conflict.read_text(), 'user data')
                    conflict.unlink()
                elif kind == 'directory':
                    self.assertEqual((conflict/'data').read_text(), 'user data')
                    (conflict/'data').unlink()
                    conflict.rmdir()
                else:
                    self.assertEqual(os.readlink(conflict), '/other/user/file')
                    conflict.unlink()

    def test_symlink_directory_not_followed(self):
        outside = self.root/'outside'
        outside.mkdir()
        self.link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            system_links.create(self.root, ('/etc/x4/a',))
        self.assertEqual(list(outside.iterdir()), [])
        self.link.unlink()
        self.link.mkdir()
        (self.link/'etc').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            system_links.create(self.root, ('/etc/x4/a',))
        self.assertEqual(list(outside.iterdir()), [])
