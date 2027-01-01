import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
from emmc.diagnostics.storage_health import count_errors,report


class StorageHealth(unittest.TestCase):
    def test_device_specific_errors(self):
        log='''[2] mmcblk1: mmc1:0001 A3A558 7.28 GiB
[6] EXT4-fs (mmcblk1p2): re-mounted. Opts: commit=1,errors=remount-ro.
[8] brcmfmac mmc2:0001: firmware load failed with error -2
[9] EXT4-fs (zram1): mounted filesystem without journal.
[10] mmcblk10: I/O error
[11] blk_update_request: I/O error, dev mmcblk1, sector 123
[12] mmc1: error -110 transferring data
[13] EXT4-fs error (device mmcblk1p2): journal error
'''
        self.assertEqual(count_errors(log,'mmcblk1','mmc1'),3)
        self.assertEqual(count_errors(log.split('[11]')[0],'mmcblk1','mmc1'),0)
        self.assertIsNone(count_errors(None,'mmcblk1'))

    def test_ext4_count_and_missing_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); counter=root/'fs/ext4/mmcblk1p2/errors_count'
            counter.parent.mkdir(parents=True);counter.write_text('0')
            d=dict(status='confirmed',device='mmcblk1',partition='mmcblk1p2',filesystem='ext4')
            r=report(d,root,lambda:None)
            self.assertEqual(r['filesystem_errors'],0)
            self.assertIsNone(r['kernel_error_events'])
            counter.write_text('4')
            self.assertEqual(report(d,root,lambda:'mmcblk1: error -110')['filesystem_errors'],4)
            counter.unlink()
            self.assertIsNone(report(d,root,lambda:'ok')['filesystem_errors'])

    def test_unconfirmed(self):
        self.assertIsNone(report({'status':'unconfirmed'},reader=lambda:1/0)['kernel_error_events'])
