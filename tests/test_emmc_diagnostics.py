import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
from emmc import emmc_diagnostics as d


class Diagnosis(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.sys=self.root/'sys'
        self.disk=self.sys/'devices/platform/mmc/block/mmcblk1'
        self.part=self.disk/'mmcblk1p2'
        self.part.mkdir(parents=True)
        (self.disk/'device').mkdir()
        (self.sys/'dev/block').mkdir(parents=True)
        (self.sys/'dev/block/179:2').symlink_to(self.part)
        for file,value in {'size':'32000000','ro':'0','device/type':'MMC','device/manfid':'0x000015',
                           'device/name':'TEST','device/life_time':'0x01 0x02','device/pre_eol_info':'0x01',
                           'mmcblk1p2/size':'10000000','mmcblk1p2/start':'1000','mmcblk1p2/dev':'179:2',
                           'mmcblk1p2/ro':'0'}.items():
            (self.disk/file).write_text(value)
        self.mount=self.root/'mountinfo'
        self.mount.write_text('20 1 179:2 / / rw,relatime - ext4 /dev/mmcblk1p2 rw\n')

    def check(self):
        return d.inspect(self.root,self.sys,self.mount,'179:2')

    def test_confirmed(self):
        result=self.check()
        self.assertEqual(result['status'],'confirmed')
        self.assertEqual(result['physical_bytes'],32000000*512)
        self.assertEqual(result['partition_bytes'],10000000*512)
        self.assertEqual(result['adjacent_bytes'],21999000*512)
        self.assertEqual(result['expansion_status'],'partition_table_check_required')
        self.assertFalse(result['can_expand'])
        self.assertEqual(result['wear_raw'],'0x01 0x02')

    def test_sd_rejected(self):
        (self.disk/'device/type').write_text('SD')
        self.assertEqual(self.check()['status'],'unconfirmed')

    def test_adjacent_partition(self):
        other=self.disk/'mmcblk1p3'
        other.mkdir()
        (other/'start').write_text('10001000')
        (other/'size').write_text('10000000')
        result=self.check()
        self.assertEqual(result['adjacent_bytes'],0)
        self.assertEqual(result['expansion_status'],'no_adjacent_space')

    def test_invalid_overlap_and_mount(self):
        other=self.disk/'mmcblk1p3'
        other.mkdir()
        (other/'start').write_text('10')
        (other/'size').write_text('10000000')
        self.assertEqual(self.check()['expansion_status'],'unconfirmed')
        self.assertFalse(self.check()['can_expand'])

    def test_readonly(self):
        self.mount.write_text('20 1 179:2 / / ro - ext4 /dev/mmcblk1p2 ro\n')
        self.assertEqual(self.check()['expansion_status'],'unsupported_or_readonly')


if __name__=='__main__':unittest.main()
