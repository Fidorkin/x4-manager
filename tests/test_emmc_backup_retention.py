"""Filesystem-only fixtures: no network or disk-management tools."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uninstaller import cleanup as u


class Retention(unittest.TestCase):
    def test_retention_and_explicit_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'emmc-expansion-abcd1234'
            folder.mkdir(mode=0o700)
            table=folder/'table.sfdisk'
            table.write_text('fixture')
            table.chmod(0o600)
            with patch.object(u,'LEDGER',root/'changes.json'):
                self.assertEqual(len(u.validate_emmc_backups(strict=True)),1)
                self.assertTrue(table.exists())
                u.remove_emmc_backups()
                self.assertFalse(folder.exists())

    def test_reject_unknown_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'emmc-expansion-abcd1234'
            folder.mkdir(mode=0o700)
            bad=folder/'table.sfdisk'
            target=root/'unrelated'
            target.write_text('keep')
            bad.symlink_to(target)
            with patch.object(u,'LEDGER',root/'changes.json'):
                with self.assertRaises(ValueError):
                    u.remove_emmc_backups()
                self.assertEqual(target.read_text(),'keep')
                bad.unlink()
                with self.assertRaises(ValueError):
                    u.validate_emmc_backups(strict=True)


if __name__=='__main__':unittest.main()
