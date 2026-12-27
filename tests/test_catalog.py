import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import sys
import shutil

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.build import build,registry as p
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'installer/update'))
import catalog as api


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.app=root/'app'
        build(self.app)
        (self.app/'.server-mode').unlink()
        old=self.app/'core/modules/system/klipper'
        self.target=self.app/'core/modules/equipment/MyKlipper'
        old.rename(self.target)
        (self.target/'data/prefs').write_text('kept')
        src=root/'package'
        shutil.copytree(str(self.target),str(src))
        manifest=p.read(src/'extension.json')
        self.old=manifest['version']
        manifest['version']='0.2.0'
        p.write(src/'extension.json',manifest)
        api.c.archive(src,root/'download.zip')
        self.blob=(root/'download.zip').read_bytes()
        self.row=dict(id=manifest['id'],version='0.2.0',tag='v2',status='current',
                      size=len(self.blob),sha256=hashlib.sha256(self.blob).hexdigest(),
                      url='https://github.com/Fidorkin/x4-manager/releases/download/v2/x4.extension.klipper-0.2.0.zip')
        self.body=dict(id=manifest['id'],version='0.2.0',installed=self.old,mode='standard',revision=1,sha256=self.row['sha256'])
        self.lock=threading.Lock()
        self.downloads=0
        self.block=False
        for obj,key,kwargs in [(api.c,'idle',{}),(api,'request',{'side_effect':self.request})]:
            mock=patch.object(obj,key,**kwargs)
            mock.start()
            self.addCleanup(mock.stop)

    def request(self,host,path,limit,token=None,redirect=False,guard=None):
        if host==api.HOST:
            return json.dumps(dict(mode=path.split('=')[-1],revision=1,enabled=True,items=[self.row])).encode()
        self.assertEqual(host,'github.com')
        self.assertIsNone(token)
        self.downloads+=1
        if self.block:
            self.row['status']='blocked'
        return self.blob

    def test_apply_after_move(self):
        self.assertEqual(api.listing(self.app)['items'][0]['installed'],self.old)
        api.update(self.app,self.body,self.lock)
        self.assertEqual(p.read(self.target/'extension.json')['version'],'0.2.0')
        self.assertEqual((self.target/'data/prefs').read_text(),'kept')

    def test_block_during_download(self):
        self.block=True
        with self.assertRaisesRegex(api.CatalogError,'catalog_changed'):
            api.update(self.app,self.body,self.lock)
        self.assertEqual(p.read(self.target/'extension.json')['version'],self.old)

    def test_mode(self):
        self.row['status']='development'
        self.assertEqual(api.listing(self.app)['items'],[])
        with patch.dict(os.environ,{'X4_DEVELOPER_TOKEN':''}):
            with self.assertRaises(api.CatalogError):
                api.choose(self.app,'developer',self.lock)
            self.assertEqual(api.settings(self.app),'standard')
        with patch.dict(os.environ,{'X4_DEVELOPER_TOKEN':'x'*32}):
            api.choose(self.app,'developer',self.lock)
            self.assertEqual(len(api.listing(self.app)['items']),1)
            self.body['mode']='developer'
            api.update(self.app,self.body,self.lock)

    def test_refuse_tamper(self):
        self.blob=b'X'+self.blob[1:]
        with self.assertRaisesRegex(api.CatalogError,'checksum_mismatch'):
            api.update(self.app,self.body,self.lock)
        self.row['url']='https://example.org/a'
        with self.assertRaisesRegex(api.CatalogError,'invalid_destination'):
            api.listing(self.app)
        self.assertEqual(self.downloads,1)

    def test_offline(self):
        (self.app/'.server-mode').write_text('offline')
        with self.assertRaisesRegex(api.CatalogError,'server_disabled'):
            api.update(self.app,self.body,self.lock)
        self.assertEqual(self.downloads,0)
