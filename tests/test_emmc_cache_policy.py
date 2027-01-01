import os
import sys
import tempfile
import unittest
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(repo/'api'),str(repo/'installer/update')]
from emmc.cleanup import apt_cache_policy as cache
from emmc.cleanup.emmc_executor import LOCK_PATHS,CleanupError


class CachePolicy(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.owner=os.getuid()
        self.path=self.root.joinpath(*cache.PARTS,cache.NAME);self.path.parent.mkdir(parents=True)
        for parts in LOCK_PATHS:
            p=self.root.joinpath(*parts);p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    def reader(self):
        value='' if self.path.is_file() and self.path.read_bytes()==cache.CONTENT else 'cache.bin'
        return 'Dir::Cache::pkgcache "{}";\nDir::Cache::srcpkgcache "{}";'.format(value,value)
    def change(self,enabled,reader=None):
        return cache.change(enabled,lambda:None,self.root,self.owner,reader or self.reader)
    def test_enable_rejected_and_restore_legacy(self):
        with self.assertRaises(CleanupError):self.change(True)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(cache.CONTENT)
        self.assertEqual(cache.status(self.root,self.owner,self.reader),dict(managed='managed',disabled=True))
        with self.assertRaises(CleanupError):self.change(True)
        self.assertEqual(self.path.read_bytes(),cache.CONTENT)
        self.assertEqual(self.change(False),dict(managed='absent',disabled=False))
        self.assertEqual(self.change(False),dict(managed='absent',disabled=False))
    def test_conflict(self):
        self.path.write_text('foreign')
        with self.assertRaises(CleanupError):self.change(True)
        with self.assertRaises(CleanupError):self.change(False)
        self.assertEqual(self.path.read_text(),'foreign')
    def test_restore_does_not_override_external_policy(self):
        self.path.write_bytes(cache.CONTENT)
        self.assertEqual(self.change(False,lambda:'Dir::Cache::pkgcache "";\nDir::Cache::srcpkgcache "";'),dict(managed='absent',disabled=True))
        self.assertFalse(self.path.exists())
    def test_no_deletion(self):
        p=self.root/'var/cache/apt/pkgcache.bin';p.parent.mkdir(parents=True,exist_ok=True);p.write_text('cache')
        self.path.write_bytes(cache.CONTENT)
        self.change(False)
        self.assertEqual(p.read_text(),'cache')
    def test_symlink_never_overwritten(self):
        other=self.root/'other';other.write_bytes(cache.CONTENT);self.path.symlink_to(other)
        with self.assertRaises(CleanupError):self.change(False)
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(other.read_bytes(),cache.CONTENT)
