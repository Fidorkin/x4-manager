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
