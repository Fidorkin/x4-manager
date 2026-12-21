import os
import sys
import tempfile
import unittest
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'api'),str(BASE/'installer/update')]
from emmc.cleanup import emmc_cleanup as c


class ScanTest(unittest.TestCase):
    def test_exact_paths_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'var/cache/apt'
            directory.mkdir(parents=True)
            index=directory/'pkgcache.bin'
            index.write_bytes(b'cache')
            (directory/'srcpkgcache.bin').symlink_to(index)
            (directory/'package.deb').write_bytes(b'not a cache index')
            policy={'rules':[dict(type='file',target='/var/cache/apt/'+s,enabled=True,
                                  versions=['10','11','12'],models=['x4-pro']) for s in
                             ('pkgcache.bin','srcpkgcache.bin','package.deb')]}
            self.assertEqual([x['path'] for x in c.scan(policy,'10','x4-pro',root,os.getuid())],
                             ['/var/cache/apt/pkgcache.bin'])
            self.assertEqual(c.scan(policy,'13','x4-pro',root,os.getuid()),[])
            os.link(str(index),str(directory/'hardlink'))
            self.assertEqual(c.scan(policy,'10','x4-pro',root,os.getuid()),[])
            (directory/'hardlink').unlink()
            directory.rename(root/'alternate')
            directory.symlink_to(root/'alternate')
            self.assertEqual(c.scan(policy,'10','x4-pro',root,os.getuid()),[])
            os_release=root/'os'
            os_release.write_text('ID=debian\nVERSION_ID="11"\n')
            self.assertEqual(c.debian_version(os_release),'11')
            os_release.write_text('ID=ubuntu\nVERSION_ID="11"\n')
            self.assertIsNone(c.debian_version(os_release))


if __name__=='__main__':unittest.main()
