"""Disk usage is local, allocated, bounded, and includes Manager data."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from api.manager_size.manager_size import allocated_bytes, SizeReader


class ManagerSize(unittest.TestCase):
    def test_workspace_data_and_external_links(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)/'x4-manager'
            root.mkdir()
            for name in ('download','temp','backups'):
                (root/name).mkdir()
            before=allocated_bytes(root)
            self.assertIsNotNone(before)
            total=0
            for name in ('download','temp','backups'):
                file=root/name/'data'
                file.write_bytes(os.urandom(16384))
                total+=file.stat().st_blocks*512
            after=allocated_bytes(root)
            self.assertGreaterEqual(after,before+total)
            external=Path(work)/'outside'
            external.write_bytes(os.urandom(1024*1024))
            (root/'link').symlink_to(external)
            os.link(root/'download/data',root/'hardlink')
            self.assertLess(allocated_bytes(root)-after, external.stat().st_blocks*512)
            self.assertEqual(allocated_bytes(root),sum(
                p.lstat().st_blocks*512 for p in [root,*root.rglob('*')]
                if p!=root/'hardlink'))

    def test_failure_is_unknown(self):
        root=Path('/not-present')
        for error in (OSError(),subprocess.TimeoutExpired('du',8),
                      subprocess.CalledProcessError(1,'du')):
            self.assertIsNone(allocated_bytes(root,Mock(side_effect=error)))
        for output in ('-1\tpath','invalid',''):
            self.assertIsNone(allocated_bytes(root,Mock(return_value=Mock(stdout=output))))

    def test_cache(self):
        clock=Mock(return_value=10)
        measure=Mock(side_effect=[4096,None,8192])
        size=SizeReader(Path('/manager'),measure,clock)
        self.assertEqual(size.read(),4096)
        clock.return_value=69
        self.assertEqual(size.read(),4096)
        clock.return_value=70
        self.assertIsNone(size.read())
        self.assertIsNone(size.read())
        clock.return_value=130
        self.assertEqual(size.read(),8192)
        self.assertEqual(measure.call_count,3)
