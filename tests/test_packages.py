from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.package import package,p
from installer.template import create


class Distribution(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('a','b'):
                package(root/name)
            self.assertEqual((root/'a/SHA256SUMS').read_bytes(),(root/'b/SHA256SUMS').read_bytes())
            rows=p.read(root/'a/catalog.json')
            self.assertEqual(len(rows),33)
            self.assertIn("x4.printer-detection", {row["id"] for row in rows})
            for row in rows:
                with zipfile.ZipFile(str(root/'a'/row['filename'])) as z:
                    self.assertIsNone(z.testzip())
                    self.assertFalse(any('data' in Path(path).parts for path in z.namelist() if not path.endswith('/')))
                    if row['id'].startswith('x4.module.'):
                        self.assertFalse(any(path.endswith('extension.json') for path in z.namelist() if not path.endswith('/')))

    def test_templates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            create('module',root/'Demo')
            create('extension',root/'Demo/Test')
            self.assertIn('local.extension.',p.metadata(root/'Demo/Test','extension')['id'])

    def test_compare_releases(self):
        from installer.verify_archive import verify
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'dist'
            package(root)
            previous=root.parent/'previous.json'
            rows=p.read(root/'catalog.json')
            p.write(previous,rows)
            self.assertEqual(verify(root,[previous]),33)
            rows[-1]['sha256']='1'*64
            p.write(previous,rows)
            with self.assertRaisesRegex(ValueError,'without version bump'):
                verify(root,[previous])
            rows[-1]['filename']='../other.zip'
            p.write(previous,rows)
            with self.assertRaisesRegex(ValueError,'Invalid'):
                verify(root,[previous])

    def test_broken_distribution(self):
        from installer.verify_archive import verify
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'dist'
            package(root)
            sums=root/'SHA256SUMS'
            original=sums.read_bytes()
            sums.write_bytes(original+original)
            with self.assertRaisesRegex(ValueError,'SHA256SUMS'):
                verify(root)
            sums.write_bytes(original)
            extra=root/'extra.zip'
            extra.touch()
            with self.assertRaisesRegex(ValueError,'unexpected'):
                verify(root)
            extra.unlink()
            next(root.glob('x4.extension.*.zip')).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'Checksum'):
                verify(root)

    def test_inconsistent_manager_payload(self):
        from installer.verify_archive import verify,digest
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'dist'
            package(root)
            rows=p.read(root/'catalog.json')
            manager=next(x for x in rows if x['id']=='x4.manager')
            archive=root/manager['filename']
            with zipfile.ZipFile(archive,'a') as z:
                z.writestr('core/modules/system/klipper/extra.txt',b'changed')
            old=manager['sha256']
            manager['sha256']=digest(archive)
            p.write(root/'catalog.json',rows)
            sums=root/'SHA256SUMS'
            sums.write_text(sums.read_text().replace(old,manager['sha256']))
            with self.assertRaisesRegex(ValueError,'x4.extension.klipper / extra.txt'):
                verify(root)

    def test_custom_module_file(self):
        from unittest.mock import patch
        from installer.build import build
        from installer.verify_archive import verify
        def with_icon(target,**kwargs):
            build(target)
            (target/'core/modules/system/icon.svg').write_text('<svg/>')
        with tempfile.TemporaryDirectory() as work,patch('installer.package.build',with_icon):
            root=Path(work)/'dist'
            package(root)
            self.assertEqual(verify(root),33)
            with zipfile.ZipFile(next(root.glob('x4.module.system-*.zip'))) as z:
                self.assertEqual(z.read('icon.svg'),b'<svg/>')
                self.assertFalse(any(f.startswith('Klipper/') for f in z.namelist()))

    def test_module_assets_after_reinstall(self):
        import shutil
        import subprocess
        from unittest.mock import patch
        from installer.build import build
        from installer.update import components as c
        def customized(target,**kwargs):
            build(target)
            folder=target/'core/modules/system'
            icons=folder/'assets/icons'
            icons.mkdir(parents=True)
            (icons/'значок.svg').write_text('<svg/>')
            (folder/'klipper').rename(folder/'Мой Klipper')
            folder.rename(target/'core/modules/Моя система')
        with tempfile.TemporaryDirectory() as work, patch('installer.package.build',customized),patch.object(c,'idle'):
            root=Path(work)
            dist=root/'dist'
            package(dist)
            kit=root/'kit'
            with zipfile.ZipFile(next(dist.glob('x4.manager-*.zip'))) as z:
                z.extractall(kit)
            app=root/'app'
            shutil.copytree(kit,app)
            for folder in p.movable_entries(app):
                shutil.rmtree(folder)
            def install(uid,to):
                row=next(row for row in p.read(dist/'catalog.json') if row['id']==uid)
                return c.action(app,'factory',to,dist/row['filename'])
            dest=install('x4.module.system','modules')
            self.assertEqual(dest,'core/modules/Моя система')
            ext=install('x4.extension.klipper',dest)
            self.assertEqual(ext,dest+'/Мой Klipper')
            self.assertEqual(p.scan(app)[3],[])
            shutil.copytree(app/dest,app/'core/modules/Копия')
            c.action(app,'detach-module','core/modules/Копия')
            after=root/'reinstalled'
            subprocess.check_call([sys.executable,'-B','installer/stage.py',str(after),'--from-tree',str(app)],cwd=str(kit))
            for folder in (dest,'core/modules/Копия'):
                self.assertEqual((after/folder/'assets/icons/значок.svg').read_text(),'<svg/>')
            self.assertEqual(p.scan(after)[2]['x4.extension.klipper'],after/ext)
            self.assertEqual(p.scan(after)[3],[])

    def test_assets_named_extension(self):
        from installer.build import build
        with tempfile.TemporaryDirectory() as work:
            app=Path(work)/'app'
            build(app)
            folder=app/'core/modules/system'
            (folder/'klipper').rename(folder/'assets')
            self.assertEqual(p.scan(app)[2]['x4.extension.klipper'],folder/'assets')
