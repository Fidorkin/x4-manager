"""Laboratory-only check of bounded sfdisk growth on disposable regular files.

Never accepts a device or path from the command line. No root, loop devices,
mounts, or changes to the production eMMC executor are needed.
"""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

SECTOR = 512
# Same MBR geometry as the factory X4 Pro reported by the owner.
CAPACITY = 15_269_888
BOOT_START, BOOT_SIZE = 32_768, 524_288
ROOT_START, ROOT_SIZE = 557_056, 14_385_152


class SfdiskImage(unittest.TestCase):
    def setUp(self):
        self.tool = shutil.which('sfdisk', path='/usr/sbin:/usr/bin:/sbin:/bin')
        if self.tool is None:
            self.fail('sfdisk is required for this dedicated integration test')
        self.temp = tempfile.TemporaryDirectory(prefix='x4-sfdisk-lab-')
        self.addCleanup(self.temp.cleanup)
        self.image = Path(self.temp.name) / 'factory.img'
        self.sentinels = [0, BOOT_START, ROOT_START, ROOT_START + ROOT_SIZE - 1, CAPACITY - 1]
        # Sparse regular file, not a block device. Only partition metadata and
        # recognizable data inside both existing partitions are materialized.
        with self.image.open('xb') as f:
            f.truncate(CAPACITY * SECTOR)
            for i, sector in enumerate(self.sentinels[1:], 1):
                f.seek(sector * SECTOR)
                f.write(bytes([i]) * SECTOR)
        self.run_tool('--no-reread', data=(
            'label: dos\nlabel-id: 0x6a783df4\nunit: sectors\n'
            f'start={BOOT_START},size={BOOT_SIZE},type=e\n'
            f'start={ROOT_START},size={ROOT_SIZE},type=83\n'))
        self.before = self.table()
        self.assertEqual(self.before['label'], 'dos')
        self.assertEqual(self.before['partitions'][0]['size'], BOOT_SIZE)
        self.assertEqual(self.before['partitions'][1]['start'], ROOT_START)
        self.assertEqual(self.before['partitions'][1]['size'], ROOT_SIZE)

    def run_tool(self, *args, data=None):
        # Refuse symlinks, devices and external paths before every command.
        self.assertEqual(self.image.parent, Path(self.temp.name))
        self.assertTrue(stat.S_ISREG(self.image.lstat().st_mode))
        result = subprocess.run([self.tool, *args, str(self.image)], input=data,
                                capture_output=True, text=True, timeout=30,
                                env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C'})
        self.assertEqual(result.returncode, 0, result.stdout + '\n' + result.stderr)
        return result.stdout

    def table(self):
        return json.loads(self.run_tool('--json'))['partitiontable']

    def sample(self):
        with self.image.open('rb') as f:
            sectors = []
            for sector in self.sentinels:
                f.seek(sector * SECTOR)
                sectors.append(hashlib.sha256(f.read(SECTOR)).hexdigest())
        return sectors

    def check_growth(self, target):
        self.run_tool('--verify')
        before_samples = self.sample()
        # Explicit start and size: never allow sfdisk to choose geometry.
        proposal = f'start={ROOT_START},size={target}\n'
        self.run_tool('--no-act', '--no-reread', '-N', '2', data=proposal)
        self.assertEqual(self.table(), self.before)
        self.assertEqual(self.sample(), before_samples)
        # Actual write is intentionally confined to the disposable image.
        self.run_tool('--no-reread', '-N', '2', data=proposal)
        self.run_tool('--verify')
        expected = json.loads(json.dumps(self.before))
        expected['partitions'][1]['size'] = target
        self.assertEqual(self.table(), expected)
        self.assertEqual(self.image.stat().st_size, CAPACITY * SECTOR)
        self.assertEqual(self.sample()[1:], before_samples[1:])

    def test_maximum_factory_growth(self):
        self.check_growth(CAPACITY - ROOT_START)

    def test_recommended_target_already_fits_factory(self):
        # Armbian stock 98% reserve rounded down to a 16 MiB boundary.
        end = (CAPACITY * 98 // (100 * 32768)) * 32768
        self.assertEqual(end, ROOT_START + ROOT_SIZE)
        self.run_tool('--verify')
        self.assertEqual(self.table(), self.before)

    def test_bounded_growth_keeps_tail_space(self):
        # An intentionally bounded intermediate end for laboratory validation;
        # this is not a third user-facing expansion mode.
        self.check_growth(ROOT_SIZE + 163840)


if __name__ == '__main__':
    unittest.main(verbosity=2)
