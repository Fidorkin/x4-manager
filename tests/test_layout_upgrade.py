"""Offline upgrades, with mocked service and private system-file fixtures."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_switch
from installer import activate as a
from installer.system import provision
from uninstaller import cleanup as u
from installer.installation import place_runtime as layout


class Upgrade(unittest.TestCase):
    def fixture(self):
        f=test_switch.Switch()
        f.setUp()
        self.addCleanup(f.doCleanups)
        return f

    def test_layouts(self):
        for dirs,state in [((),False),(layout.LEGACY,False),(layout.DIAGNOSTIC_LAYOUT,False),
                           (layout.DIRECTORIES,False),(layout.DIRECTORIES,True),(layout.STORAGE_LAYOUT,True)]:
            with self.subTest(dirs=dirs,state=state):
                f=self.fixture()
                if dirs:
                    layout.split(f.app,dirs,relocate_state=state,downloads=False)
                (a.p.storage(f.app,'data')/'example').write_text('kept')
                a.p.state_file(f.app,'.server-mode').write_text('offline')
                slot=a.activate(f.root,f.service,f.prepare,upgrade=True)
                self.assertEqual(layout.placed(slot),dirs)
                self.assertTrue(a.p.download_layout(f.app))
                self.assertEqual((f.root/'data/example').read_text(),'kept')
                self.assertEqual((f.root/'installer/.server-mode').read_text(),'offline')
                a.switch_runtime.validate(f.app)

    def test_rollback_and_conflict(self):
        f=self.fixture()
        f.service.fail=True
        with self.assertRaises(RuntimeError):
            a.activate(f.root,f.service,f.prepare,upgrade=True)
        self.assertEqual(a.identity(f.app),f.original)
        for name in layout.STORAGE_LAYOUT+('download',):
            self.assertFalse((f.root/name).exists())
        (f.root/'api').mkdir()
        with self.assertRaises(FileExistsError):
            a.switch_runtime.layout_check(f.app)

    def test_interruption(self):
        f=self.fixture()
        layout.split(f.app,layout.LEGACY)
        transfer=a.switch_runtime.transfer
        def interrupt(live,*args):
            transfer(live,*args)
            if live.name=='data':
                raise RuntimeError('interrupted')
        with patch.object(a.switch_runtime,'transfer',side_effect=interrupt),patch.object(a,'recover',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                a.activate(f.root,f.service,f.prepare,upgrade=True)
        a.recover(f.root,f.service)
        self.assertEqual(layout.placed(f.app),layout.LEGACY)
        a.switch_runtime.validate(f.app)
        self.assertFalse((f.root/'data').exists())

    def test_helper(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            helper=root/'helper'
            with patch.multiple(u,HELPER=str(helper),SUDOERS=root/'policy',SERVICE=root/'unit',
                                RULE=root/'ufw',LEDGER=root/'changes.json',idle=lambda:None),patch.object(provision,'HELPER_TEXT','new'):
                for path in (helper,u.SUDOERS,u.SERVICE):
                    path.write_text('old')
                with patch.object(u,'SERVICE_HASH',u.digest(u.SERVICE)):
                    u.record()
                    original=u.LEDGER.read_bytes()
                    def run(check=False):
                        provision.upgrade_helper(u,check,os.geteuid())
                    run(True)
                    self.assertEqual(helper.read_text(),'old')
                    write=provision.durable_write
                    def fail(path,data,mode):
                        if path==u.LEDGER and data!=original:
                            raise OSError('disk error')
                        write(path,data,mode)
                    with patch.object(provision,'durable_write',side_effect=fail):
                        with self.assertRaises(OSError):
                            run()
                    self.assertEqual(helper.read_text(),'old')
                    self.assertEqual(u.LEDGER.read_bytes(),original)
                    run()
                    self.assertEqual(helper.read_text(),'new')
                    u.verify()
                    u.SUDOERS.write_text('changed')
                    with self.assertRaises(ValueError):
                        run()

    def test_emmc_privilege_transaction(self):
        for failure in ('helper','policy','changes.json',None):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as work:
                root=Path(work)
                helper=root/'helper'
                with patch.multiple(u,HELPER=str(helper),SUDOERS=root/'policy',SERVICE=root/'unit',
                                    RULE=root/'ufw',LEDGER=root/'changes.json',idle=lambda:None,
                                    run=lambda *a,**k:None),patch.multiple(provision,HELPER_TEXT='new',EMMC_PERMISSION=True):
                    helper.write_text('old')
                    u.SERVICE.write_text('unit')
                    old_policy=provision.sudo_policy(u)
                    u.SUDOERS.write_bytes(old_policy)
                    with patch.object(u,'SERVICE_HASH',u.digest(u.SERVICE)):
                        u.record()
                        original=u.LEDGER.read_bytes()
                        write=provision.durable_write
                        fired=[]
                        def fail(path,data,mode):
                            if path.name==failure and not fired:
                                fired.append(True)
                                raise OSError('disk error')
                            return write(path,data,mode)
                        if failure:
                            with patch.object(provision,'durable_write',side_effect=fail):
                                with self.assertRaises(OSError):
                                    provision.upgrade_helper(u,owner=os.geteuid())
                            self.assertEqual(helper.read_text(),'old')
                            self.assertEqual(u.SUDOERS.read_bytes(),old_policy)
                            self.assertEqual(u.LEDGER.read_bytes(),original)
                            self.assertFalse((root/'helper_upgrade.json').exists())
                        provision.upgrade_helper(u,owner=os.geteuid())
                        self.assertEqual(u.SUDOERS.read_bytes(),provision.sudo_policy(u,True))
                        self.assertIn(b' emmc-cleanup',u.SUDOERS.read_bytes())
                        u.verify()
                        with patch.object(provision,'EMMC_PERMISSION',False):
                            provision.upgrade_helper(u,owner=os.geteuid())
                        self.assertEqual(u.SUDOERS.read_bytes(),old_policy)
                        u.verify()

    def test_legacy_policy_adds_readonly_expansion_check(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            helper=root/'helper'
            with patch.multiple(u,HELPER=str(helper),SUDOERS=root/'policy',SERVICE=root/'unit',
                                RULE=root/'ufw',LEDGER=root/'changes.json',idle=lambda:None,
                                run=lambda *a,**k:None),patch.multiple(provision,HELPER_TEXT='new',EMMC_PERMISSION=False):
                helper.write_text('old')
                u.SERVICE.write_text('unit')
                u.SUDOERS.write_bytes(provision.sudo_policy(u,False,False,capacity=False,emmc_tools=False))
                with patch.object(u,'SERVICE_HASH',u.digest(u.SERVICE)):
                    u.record()
                    provision.upgrade_helper(u,owner=os.geteuid())
                    self.assertEqual(u.SUDOERS.read_bytes(),provision.sudo_policy(u,False,True))
                    self.assertIn(b' emmc-expansion-check',u.SUDOERS.read_bytes())
                    self.assertIn(b' emmc-capacity',u.SUDOERS.read_bytes())
                    self.assertNotIn(b' emmc-cleanup',u.SUDOERS.read_bytes())
                    u.verify()
