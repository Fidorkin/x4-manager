import os
import sys
import tempfile
import unittest
import subprocess
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'api'),str(BASE/'installer/update')]
from emmc.cleanup import emmc_executor as e
from emmc.cleanup import emmc_cleanup as c


class ExecutorTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.owner=os.getuid()
        for parts in e.LOCK_PATHS:
            path=self.root.joinpath(*parts)
            path.parent.mkdir(parents=True,exist_ok=True)
            path.touch()
        self.directory=self.root.joinpath(*e.APT_DIRECTORY)
        for name in ('pkgcache.bin','srcpkgcache.bin','package.deb'):
            (self.directory/name).write_bytes(b'test data')
        self.policy={'rules':[dict(type='file',target='/var/cache/apt/'+s,enabled=True,
                                  versions=['10','11','12'],models=['x4-pro']) for s in
                             ('pkgcache.bin','srcpkgcache.bin','package.deb')]}
        self.logs=[]

    def selection(self):
        return {r['path']:r['identity'] for r in c.scan(self.policy,'10','x4-pro',self.root,self.owner)}

    def delete(self,selection,idle=lambda:None):
        return e.delete_verified(self.policy,'10','x4-pro',selection,idle,
                                 lambda status,path:self.logs.append((status,path)),
                                 self.root,self.owner)

    def test_selected_only(self):
        selection=self.selection()
        selection.pop('/var/cache/apt/srcpkgcache.bin')
        result=self.delete(selection)
        self.assertEqual(result[0]['status'],'deleted')
        self.assertFalse((self.directory/'pkgcache.bin').exists())
        self.assertTrue((self.directory/'srcpkgcache.bin').exists())
        self.assertTrue((self.directory/'package.deb').exists())
        self.assertEqual(len(self.logs),2)
        self.assertTrue(all(self.root.joinpath(*parts).exists() for parts in e.LOCK_PATHS))

    def test_reject_other_file(self):
        self.assertRaises(e.CleanupError,self.delete,{'/var/cache/apt/package.deb':[0]*5})
        self.assertTrue((self.directory/'package.deb').exists())

    def test_changed_since_scan(self):
        selection=self.selection()
        (self.directory/'srcpkgcache.bin').write_bytes(b'changed')
        self.assertRaises(e.CleanupError,self.delete,selection)
        self.assertTrue((self.directory/'pkgcache.bin').exists())

    def test_symlink_and_hardlink(self):
        selection=self.selection()
        path=self.directory/'pkgcache.bin'
        path.unlink()
        path.symlink_to(self.directory/'package.deb')
        self.assertRaises(e.CleanupError,self.delete,selection)
        path.unlink()
        os.link(self.directory/'package.deb',path)
        self.assertRaises(e.CleanupError,self.delete,selection)
        self.assertTrue((self.directory/'package.deb').exists())

    def test_print_busy_recheck(self):
        selection=self.selection()
        calls=[]
        def idle():
            calls.append(1)
            if len(calls)==2:
                raise e.CleanupError('printer_busy')
        self.assertRaises(e.CleanupError,self.delete,selection,idle)
        self.assertTrue((self.directory/'pkgcache.bin').exists())

    def test_apt_lock_from_other_process(self):
        path=self.root.joinpath(*e.LOCK_PATHS[0])
        proc=subprocess.Popen([sys.executable,'-c',
            'import fcntl,sys; f=open(sys.argv[1],"r+"); fcntl.lockf(f,fcntl.LOCK_EX); print("ready",flush=True); sys.stdin.read()',str(path)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        try:
            self.assertEqual(proc.stdout.readline().strip(),'ready')
            self.assertRaisesRegex(e.CleanupError,'apt_busy',self.delete,self.selection())
            self.assertTrue((self.directory/'pkgcache.bin').exists())
        finally:
            proc.communicate(timeout=5)

    def test_missing_lock(self):
        self.root.joinpath(*e.LOCK_PATHS[0]).unlink()
        self.assertRaises(OSError,self.delete,self.selection())
        self.assertTrue((self.directory/'pkgcache.bin').exists())


if __name__=='__main__':unittest.main()
