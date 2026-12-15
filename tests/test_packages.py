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
            self.assertEqual(len(rows),21)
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
        from installer.verify import verify
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'dist'
            package(root)
            previous=root.parent/'previous.json'
            rows=p.read(root/'catalog.json')
            p.write(previous,rows)
            self.assertEqual(verify(root,[previous]),21)
            rows[-1]['sha256']='1'*64
            p.write(previous,rows)
            with self.assertRaisesRegex(ValueError,'without version bump'):
                verify(root,[previous])
            rows[-1]['filename']='../other.zip'
            p.write(previous,rows)
            with self.assertRaisesRegex(ValueError,'Invalid'):
                verify(root,[previous])

    def test_broken_distribution(self):
        from installer.verify import verify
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
