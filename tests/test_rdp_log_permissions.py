"""Read-only log classification with mocked passwd/group and stat metadata."""
from pathlib import Path
import stat
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'api'),str(ROOT/'installer/update')]
from rdp import rdp_diagnostics as r

class LogPermissions(unittest.TestCase):
    def classify(self,uid=110,gid=4,mode=stat.S_IFREG|0o640,groups=None):
        path=Mock()
        path.lstat.return_value=SimpleNamespace(st_mode=mode,st_uid=uid,st_gid=gid)
        groups={'adm':4,'xrdp':111} if groups is None else groups
        def getgrnam(name):
            return SimpleNamespace(gr_gid=groups[name])
        with patch.object(r.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=110)),patch.object(r.grp,'getgrnam',side_effect=getgrnam):
            return r.log_state(path)

    def test_debian_default_and_older_repair(self):
        self.assertEqual(self.classify(),'present')
        self.assertEqual(self.classify(gid=111),'present')
        self.assertEqual(self.classify(groups={'adm':4}),'present')
        self.assertEqual(self.classify(gid=111,groups={'xrdp':111}),'present')

    def test_reject_other_permissions_and_nonregular(self):
        for fields in ({'uid':0},{'gid':5},{'mode':stat.S_IFREG|0o644},{'mode':stat.S_IFREG|0o660},{'groups':{}}):
            self.assertEqual(self.classify(**fields),'unexpected_permissions')
        self.assertEqual(self.classify(mode=stat.S_IFLNK|0o640),'invalid')
        self.assertEqual(self.classify(mode=stat.S_IFDIR|0o640),'invalid')

if __name__=='__main__':
    unittest.main()
