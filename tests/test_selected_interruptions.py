"""Selected-update interruption contracts, using only temporary fixture trees."""
import unittest
from unittest.mock import patch

import test_online_update_foundation as fixtures
import test_online_update_activation as activation_fixtures
from installer.downloader.transport import Offline
from installer.printer_safety.check_print_state import PrintBlocked
from installer.recovery import activation as a
from installer.state.operation_state import atomic_json
from installer.update.selected_activation import apply
from installer.update.selection import select
from installer.verification.maintenance_inventory import RECEIPT, receipt


class SelectedInterruptions(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download
    fresh=fixtures.Release.fresh
    installed=activation_fixtures.Activation.installed
    identities=activation_fixtures.Activation.identities

    def prepare(self):
        self.root=self.installed()
        atomic_json(self.root/'app'/RECEIPT,receipt(self.catalog))
        self.api=self.root/'api/start_HTTP_server.py';self.api.write_text('broken')
        self.original=self.identities(self.root)
        self.previous_receipt=(self.root/'app'/RECEIPT).read_bytes()
        self.service=activation_fixtures.FakeService(self.root)
        self.order,self.aliases,self.previous=select(self.root,self.catalog,['x4.api'])
        self.assertEqual(self.order,['x4.api'])

    def run_selected(self,online=lambda:True,guard=lambda:None,download=None):
        return apply(self.root,self.catalog,self.order,self.aliases,self.previous,
                     self.service,online,guard,download=download or self.download)

    def assert_old_tree(self):
        self.assertEqual(self.identities(self.root),self.original)
        self.assertEqual(self.api.read_text(),'broken')
        self.assertEqual((self.root/'app'/RECEIPT).read_bytes(),self.previous_receipt)
        self.assertEqual((self.root/'data/preferences.json').read_text(),'{"keep":true}')
        self.assertEqual((self.root/'logs/user.log').read_text(),'keep')
        self.assertEqual((self.root/'backups/components/user.bak').read_text(),'keep')
        self.assertTrue(self.service.running)
        self.assertFalse((self.root/a.JOURNAL).exists())
        self.assertEqual(list((self.root/'download').glob('.selected-*')),[])
        self.assertEqual(list((self.root/'temp').glob('.selected-*')),[])

    def test_connection_lost_mid_download(self):
        self.prepare()
        def interrupted(row,dest,online,guard):
            dest.write_bytes(b'partial package')
            raise OSError('simulated_network_loss')
        with self.assertRaisesRegex(OSError,'simulated_network_loss'):
            self.run_selected(download=interrupted)
        self.assertEqual(self.service.calls,[])
        self.assert_old_tree()

    def test_print_starts_after_download_before_activation(self):
        self.prepare();printing=[False]
        def guard():
            if printing[0]:raise PrintBlocked('printer_printing')
        def download(*args):
            self.download(*args);printing[0]=True
        with self.assertRaisesRegex(PrintBlocked,'printer_printing'):
            self.run_selected(guard=guard,download=download)
        self.assertEqual(self.service.calls,[])
        self.assert_old_tree()

    def after_exchange(self,mode):
        self.prepare();interrupted=[False];writes=[];transfer=a.transfer
        def exchange(live,saved):
            transfer(live,saved);writes.append(live.name);interrupted[0]=True
        def guard():
            if interrupted[0] and mode!='offline':raise PrintBlocked('printer_'+mode)
        # The real rollback must run and is deliberately not gated by print
        # state or ONLINE: only restoring the previous coherent tree is safe.
        with patch.object(a,'transfer',exchange):
            expected=Offline if mode=='offline' else PrintBlocked
            with self.assertRaises(expected):
                self.run_selected(online=lambda:mode!='offline' or not interrupted[0],guard=guard)
        self.assertEqual(len(writes),2) # one forward exchange, one rollback
        self.assertEqual(self.service.calls,['stop','rollback-stop','rollback-start'])
        self.assert_old_tree()

    def test_paused_after_first_exchange(self):self.after_exchange('paused')
    def test_unknown_after_first_exchange(self):self.after_exchange('unknown')
    def test_offline_after_first_exchange(self):self.after_exchange('offline')

    def test_power_loss_after_exchange_and_recovery(self):
        self.prepare();transfer=a.transfer
        def interrupted(live,saved):
            transfer(live,saved);raise SystemExit('simulated_power_loss')
        with patch.object(a,'transfer',interrupted),patch.object(a,'recover',side_effect=SystemExit):
            with self.assertRaises(SystemExit):self.run_selected()
        self.assertTrue((self.root/a.JOURNAL).exists())
        self.assertNotEqual(self.identities(self.root),self.original)
        self.assertFalse(self.service.running)
        a.recover(self.root,self.service)
        self.assert_old_tree()


if __name__=='__main__':unittest.main()
