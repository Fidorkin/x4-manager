"""Offline flow from an empty core/modules/ folder through reinstallation."""
from pathlib import Path
import tempfile
import shutil
import sys
import subprocess
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.package import package,p
from installer.update import components as c


class Factory(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.dist=self.root/'dist'
        self.kit=self.root/'kit'
        package(self.dist)
        with zipfile.ZipFile(str(next(self.dist.glob('x4.manager-*.zip')))) as archive:
            archive.extractall(str(self.kit))
        self.app=self.root/'app'
        shutil.copytree(str(self.kit),str(self.app))
        for folder in p.movable_entries(self.app):
            shutil.rmtree(str(folder))
        guard=patch.object(c,'idle')
        self.guard=guard.start()
        self.addCleanup(guard.stop)

    def install(self,identity,target='modules'):
        row=next(row for row in p.read(self.dist/'catalog.json') if row['id']=='x4.'+identity)
        return c.action(self.app,'factory',target,self.dist/row['filename'])

    def test_fill_core(self):
        self.assertEqual(len(p.scan(self.app)[1]),5)
        for key in ('system','equipment','development','klipper-config'):
            self.install('module.'+key)
        for key in p.read(p.release_file(self.app,'factory.json')).values():
            if key['kind']=='extension':
                self.install(key['id'][3:],'core/modules/klipper_config' if key['id'].startswith(('x4.extension.macros-','x4.extension.klipper-config_')) else 'core/modules/equipment')
        modules,items,_,issues=p.scan(self.app)
        self.assertEqual(len(modules),6)
        self.assertEqual(len(items),21)
        self.assertFalse(issues)
        self.assertEqual(items['system-klipper']['module'],'equipment')
        subprocess.check_call([sys.executable,'-B','-c',"""import runtime_paths; from card_management import manager_cards as m
assert m.sync()['issues']==[]
assert len(m.sync()['items'])==21
assert m.web_asset(m.ROOT/'web/index.html').count(b'data-order-id="system-klipper"')==1
"""],cwd=str(self.app/'core'))

    def test_split_factory_metadata(self):
        from installer.installation.place_runtime import split
        split(self.app)
        self.assertEqual(p.release_file(self.app,'factory.json'),self.root/'installer/factory.json')
        module=self.install('module.system')
        card=self.install('extension.klipper',module)
        self.assertEqual(p.scan(self.app)[2]['x4.extension.klipper'],self.app/card)

    def test_local_module_reinstall(self):
        target=c.action(self.app,'create-module','Рабочий стол')
        card=self.install('extension.klipper',target)
        (self.app/card/'data/user').write_text('kept')
        other=self.root/'next'
        subprocess.check_call([sys.executable,'-B','installer/stage.py',str(other),'--from-tree',str(self.app)],cwd=str(self.kit))
        self.assertEqual(p.scan(other)[2]['x4.extension.klipper'],other/card)
        self.assertEqual((other/card/'data/user').read_text(),'kept')
        self.assertEqual(len(p.scan(other)[1]),6)

    def test_disabled_and_trashed_ids(self):
        module=self.install('module.system')
        alt=self.install('module.equipment')
        card=self.install('extension.klipper',module)
        c.action(self.app,'disable',card)
        with self.assertRaises(FileExistsError):
            self.install('extension.klipper',alt)
        c.action(self.app,'enable',card)
        token=c.action(self.app,'trash',card)
        with self.assertRaises(FileExistsError):
            self.install('extension.klipper',alt)
        c.action(self.app,'restore',token)
        self.assertTrue((self.app/card).is_dir())

    def test_modified_or_wrong_kind(self):
        with self.assertRaises(ValueError):
            self.install('extension.klipper')
        file=next(self.dist.glob('x4.module.system-*.zip'))
        with zipfile.ZipFile(str(file),'a') as z:
            z.writestr('extra','unexpected')
        with self.assertRaises(ValueError):
            self.install('module.system')
        self.assertEqual(p.movable_entries(self.app),[])

    def test_busy(self):
        self.guard.side_effect=RuntimeError('busy')
        with self.assertRaises(RuntimeError):
            self.install('module.system')
        self.assertEqual(p.movable_entries(self.app),[])
