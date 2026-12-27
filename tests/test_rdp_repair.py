"""Simulate systemd and Moonraker. Only write under a temporary directory."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
from installer.system import provision

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'api'), str(ROOT/'installer/update')]
from rdp import rdp_repair as r


class Repair(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)/'xrdp.service.d'
        self.path = self.directory/r.NAME
        self.idle = Mock()
        self.report = {'known_pattern': True}
        for target, name, value in [(r.diag,'inspect',self.report),(r.diag,'output','enabled'),
                                    (r,'systemctl',None),(r.time,'sleep',None),(r.os,'access',True)]:
            context = patch.object(target,name,return_value=value)
            context.start()
            self.addCleanup(context.stop)

    def apply(self):
        r.repair(self.idle,self.directory,os.getuid())

    def test_success(self):
        r.diag.inspect.side_effect=[self.report,self.report,dict(service='active',log='present',port_listening=True)]
        self.apply()
        self.assertEqual(self.path.read_bytes(),r.CONFIG)
        self.assertEqual(self.idle.call_count,3)

    def test_running_xrdp_gets_boot_fix_without_restart(self):
        report=dict(persistent_candidate=True,service='active',log='present',port_listening=True)
        r.diag.inspect.return_value=report
        self.apply()
        self.assertEqual(self.path.read_bytes(),r.CONFIG)
        r.systemctl.assert_called_once_with('daemon-reload')
        self.assertFalse(r.eligible(report,self.directory,os.getuid()))

    def test_busy_before_write(self):
        self.idle.side_effect=RuntimeError()
        with self.assertRaises(RuntimeError): self.apply()
        self.assertFalse(self.directory.exists())
        r.systemctl.assert_not_called()

    def test_print_started_before_start(self):
        self.idle.side_effect=[None,None,RuntimeError()]
        with self.assertRaises(RuntimeError): self.apply()
        self.assertFalse(self.path.exists())
        self.assertEqual([x.args for x in r.systemctl.call_args_list],[('daemon-reload',)]*2)

    def test_changed_diagnosis(self):
        r.diag.inspect.side_effect=[self.report,{'known_pattern':False}]
        with self.assertRaises(RuntimeError): self.apply()
        self.assertFalse(self.path.exists())

    def test_failed_start_then_retry(self):
        r.systemctl.side_effect=[None,RuntimeError(),None]
        with self.assertRaises(RuntimeError): self.apply()
        self.assertFalse(self.path.exists())
        r.systemctl.side_effect=None
        self.test_success_after_retry()

    def test_success_after_retry(self):
        r.diag.inspect.side_effect=[self.report,self.report,dict(service='active',log='present',port_listening=True)]
        self.apply()
        self.assertEqual(self.path.read_bytes(),r.CONFIG)

    def test_preexisting(self):
        self.directory.mkdir()
        self.path.write_bytes(r.CONFIG)
        r.systemctl.side_effect=RuntimeError()
        with self.assertRaises(RuntimeError): self.apply()
        self.assertEqual(self.path.read_bytes(),r.CONFIG)

    def test_foreign_and_link(self):
        self.directory.mkdir()
        self.path.write_text('custom')
        with self.assertRaises(RuntimeError): self.apply()
        self.assertEqual(self.path.read_text(),'custom')
        self.path.unlink()
        self.path.symlink_to('absent')
        with self.assertRaises(RuntimeError): self.apply()
        self.assertTrue(self.path.is_symlink())
        r.systemctl.assert_not_called()

    def test_admin_edit_survives(self):
        def change(*args):
            self.path.write_text('changed')
            raise RuntimeError()
        r.systemctl.side_effect=change
        with self.assertRaises(RuntimeError): self.apply()
        self.assertEqual(self.path.read_text(),'changed')

    def test_disabled_unit(self):
        r.diag.output.return_value=None
        with self.assertRaises(RuntimeError): self.apply()
        self.assertFalse(self.directory.exists())

    def test_policy(self):
        helper=Mock(HELPER='/usr/local/sbin/x4-manager-maintenance')
        old=provision.sudo_policy(helper,True,rdp=False)
        self.assertEqual(provision.sudo_policy(helper,True,rdp_packages=False,rdp_repositories=False),old.rstrip()+b', '+helper.HELPER.encode()+b' rdp-log-fix\n')
