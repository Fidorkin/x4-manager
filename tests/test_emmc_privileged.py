import os
import json
import sys
import tempfile
import unittest
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'api'),str(BASE/'installer/update')]
from emmc import emmc_privileged as p
from emmc.cleanup.emmc_executor import CleanupError


class RevisionTest(unittest.TestCase):
    def test_root_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            guard=lambda revision,payload:p.revision_guard({'revision':revision},json.dumps({'payload':payload}),path,os.getuid())
            with guard(2,'two'):
                pass
            with self.assertRaises(CleanupError):
                with guard(1,'one'): pass
            with self.assertRaises(CleanupError):
                with guard(2,'other'): pass
            with guard(2,'two'): pass
            with guard(3,'three'): pass
            self.assertEqual(json.loads((path/p.RECEIPT).read_text())['revision'],3)
            (path/p.RECEIPT).unlink()
            (path/p.RECEIPT).symlink_to('/etc/passwd')
            with self.assertRaises(OSError):
                with guard(4,'four'): pass


if __name__=='__main__':unittest.main()
