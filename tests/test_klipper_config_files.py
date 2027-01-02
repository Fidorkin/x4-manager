"""Filesystem tests on disposable config trees, with no printer or actual user files."""
from datetime import datetime
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from api.backup_operations import klipper_files as f
from api.backup_operations.klipper_paths import config_root

class Backups(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name).resolve()
        self.source=self.home/'klipper_config';self.source.mkdir()
        self.root=self.home/'x4-manager';self.root.mkdir()
        self.folder=f.storage(self.root,True)
        self.printer=self.source/'printer.cfg';self.printer.write_text('[printer]')
        self.auto=self.source/'printer-20270102_173015.cfg';self.auto.write_text('old')
        self.guard=lambda:None

    def test_snapshot_preserves_tree_links_permissions_and_excludes_automatic(self):
        other=self.home/'external';other.write_text('outside')
        (self.source/'external.cfg').symlink_to(other)
        (self.source/'broken.cfg').symlink_to('not-present')
        (self.source/'MACROS').mkdir()
        (self.source/'MACROS'/'start.cfg').write_text('macro')
        self.printer.chmod(0o640)
        result=f.snapshot(self.source,self.folder,self.guard,datetime(2027,1,2,12,30,1))
        dest=self.folder/result['name']
        self.assertEqual(result['name'],'2027-01-02.12-30-01')
        self.assertEqual((dest/'printer.cfg').read_text(),'[printer]')
        self.assertEqual((dest/'printer.cfg').stat().st_mode&0o777,0o640)
        self.assertEqual((dest/'printer.cfg').stat().st_uid,self.printer.stat().st_uid)
        self.assertEqual((dest/'printer.cfg').stat().st_gid,self.printer.stat().st_gid)
        self.assertEqual(os.readlink(str(dest/'external.cfg')),str(other))
        self.assertTrue((dest/'broken.cfg').is_symlink())
        self.assertEqual((dest/'MACROS'/'start.cfg').read_text(),'macro')
        self.assertFalse((dest/self.auto.name).exists())
        self.assertTrue(self.auto.exists())
        self.assertEqual(f.snapshot(self.source,self.folder,self.guard,datetime(2027,1,2,12,30,1))['name'],result['name']+'_1')
        report=f.listing(self.source,self.folder)
        self.assertEqual(report['snapshots']['count'],2)
        self.assertEqual(report['current']['count'],1)
        self.assertEqual(report['stored']['count'],0)

    def test_transfer_collision_and_repeat(self):
        target=f.printer_storage(self.folder,True)
        (target/self.auto.name).write_text('other')
        first=f.move_automatic(self.source,target,self.guard)
        self.assertEqual(first,{'moved':1,'duplicates':0,'renamed':1,'errors':0})
        self.assertFalse(self.auto.exists())
        suffix=target/(self.auto.stem+'_1.cfg')
        self.assertEqual(suffix.read_text(),'old')
        self.assertEqual((target/self.auto.name).read_text(),'other')
        self.auto.write_text('old')
        second=f.move_automatic(self.source,target,self.guard)
        self.assertEqual(second['duplicates'],1)
        self.assertFalse(self.auto.exists())
        self.assertEqual(len(list(target.iterdir())),2)
        self.assertTrue(self.printer.exists())

    def test_unsafe_destination_and_failed_copy_keep_source(self):
        target=f.printer_storage(self.folder,True)
        (target/self.auto.name).symlink_to(self.printer)
        f.move_automatic(self.source,target,self.guard)
        self.assertEqual(self.printer.read_text(),'[printer]')
        self.auto.write_text('different')
        with patch.object(f,'copy_regular',side_effect=OSError('failure')):
            report=f.move_automatic(self.source,target,self.guard)
        self.assertEqual(report['errors'],1)
        self.assertEqual(self.auto.read_text(),'different')
        self.assertTrue((target/self.auto.name).is_symlink())

    def test_failed_snapshot_not_published(self):
        with patch.object(f,'copy_regular',side_effect=OSError('failure')):
            with self.assertRaises(OSError):
                f.snapshot(self.source,self.folder,self.guard)
        self.assertEqual(list(self.folder.iterdir()),[])

    def test_no_follow_automatic_link(self):
        self.auto.unlink();self.auto.symlink_to(self.printer)
        target=f.printer_storage(self.folder,True)
        self.assertEqual(f.move_automatic(self.source,target,self.guard)['moved'],0)
        self.assertTrue(self.auto.is_symlink())

    def test_resolve_config_root(self):
        class Connection:
            def __init__(self,*args,**kwargs):pass
            def request(self,method,path):
                assert path=='/server/files/roots'
            def getresponse(self):
                response=io.BytesIO(json.dumps({'result':[{'name':'config','path':str(path)}]}).encode())
                response.status=200
                return response
            def close(self):pass
        path=self.source
        self.assertEqual(config_root(self.root,Connection),self.source)
        path=self.home
        with self.assertRaises(ValueError):
            config_root(self.root,Connection)

if __name__=='__main__':unittest.main()
