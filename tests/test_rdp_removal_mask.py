"""Debian removal masks, tested against temporary files only."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/name) for name in ('api','installer/update')]
from rdp import rdp_diagnostics as diag
from rdp.packages import rdp_packages as packages
from rdp.packages import rdp_repositories as repositories

MASKED=dict(LoadState='masked',ActiveState='inactive',FragmentPath='/dev/null',DropInPaths='')
class RemovalMask(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.link=self.root/'etc/systemd/system/xrdp.service'
        self.marker=self.root/'var/lib/systemd/deb-systemd-helper-masked/xrdp.service'
        self.link.parent.mkdir(parents=True)
        self.marker.parent.mkdir(parents=True)
        self.link.symlink_to('/dev/null')
        self.marker.touch()
    def match(self,unit=MASKED,status='rc'):
        return diag.debian_removal_mask(unit,status,self.root,os.getuid())
    def test_normal_removal(self):
        self.assertTrue(self.match())
        self.assertEqual(diag.classify_package('rc'),'absent')
    def test_manual_unknown_mask(self):
        self.marker.unlink()
        self.assertFalse(self.match())
        self.marker.symlink_to('/dev/null')
        self.assertFalse(self.match())
    def test_unsafe_marker_link_and_permissions(self):
        self.marker.chmod(0o664)
        self.assertFalse(self.match())
        self.marker.chmod(0o644);self.marker.write_text('other')
        self.assertFalse(self.match())
        self.marker.write_text('')
        self.marker.parent.chmod(0o775)
        self.assertFalse(self.match())
        self.marker.parent.chmod(0o755)
        self.link.unlink();self.link.symlink_to('/etc/passwd')
        self.assertFalse(self.match())
    def test_state_must_match(self):
        for status in ('ii','un','pn','iF',None):
            self.assertFalse(self.match(status=status))
        for override in ({'ActiveState':'active'},{'FragmentPath':'/run/systemd/system/xrdp.service'},
                         {'LoadState':'loaded'},{'DropInPaths':'/etc/custom.conf'}):
            self.assertFalse(self.match(dict(MASKED,**override)))
        runtime=self.root/'run/systemd/system/xrdp.service';runtime.parent.mkdir(parents=True);runtime.symlink_to('/dev/null')
        self.assertFalse(self.match())
    def test_apt_only_does_not_unmask(self):
        report=dict(debian='10',package='absent',unit='masked',debian_removal_mask=True,port_listening=False)
        self.assertTrue(packages.allowed(report,'install'))
        for overrides in ({'debian_removal_mask':False},{'port_listening':True},{'port_listening':None},{'package':'partial'}):
            self.assertFalse(packages.allowed(dict(report,**overrides),'install'))
        installed=dict(package='installed',unit='loaded')
        with patch.object(repositories,'status',return_value='archive'),patch.object(diag,'inspect',side_effect=[report,report,installed]),patch.object(diag,'package_state',return_value='installed'),patch.object(packages,'run',side_effect=['Inst xrdp (1 Debian)','']) as run:
            packages.apply('install',Mock())
            self.assertEqual(run.call_count,2)
            self.assertTrue(all(call.args[0][0]=='/usr/bin/apt-get' for call in run.call_args_list))
            self.assertTrue(self.link.is_symlink())
    def test_failed_or_changed_mask(self):
        report=dict(debian='10',package='absent',unit='masked',debian_removal_mask=True,port_listening=False)
        with patch.object(repositories,'status',return_value='archive'),patch.object(diag,'inspect',side_effect=[report,dict(report,debian_removal_mask=False)]),patch.object(packages,'run',return_value='Inst xrdp (1 Debian)') as run:
            with self.assertRaises(RuntimeError): packages.apply('install',Mock())
            self.assertEqual(run.call_count,1)
        with patch.object(repositories,'status',return_value='archive'),patch.object(diag,'inspect',side_effect=[report,report,dict(unit='masked')]),patch.object(diag,'package_state',return_value='installed'),patch.object(packages,'run',side_effect=['Inst xrdp (1 Debian)','']):
            with self.assertRaises(RuntimeError): packages.apply('install',Mock())
