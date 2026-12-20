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

    def test_rdp_recovery_backup_retention_and_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'rdp-apt-backups'/'apt-abcd1234'
            folder.parent.mkdir(mode=0o700)
            folder.mkdir(mode=0o700)
            copied=folder/'0.list'
            copied.write_text('original APT source')
            copied.chmod(0o600)
            manifest=folder/'manifest.json'
            manifest.write_text('[]')
            manifest.chmod(0o600)
            with patch.object(u,'LEDGER',root/'changes.json'):
                self.assertTrue(u.validate_retained_backups())
                self.assertEqual(copied.read_text(),'original APT source')
                unknown=root/'changes.json'
                unknown.write_text('unexpected ledger')
                with self.assertRaisesRegex(ValueError,'Unexpected integration directory content'):
                    u.validate_retained_backups()
                unknown.unlink()
                bad=folder/'unknown'
                bad.symlink_to(copied)
                with self.assertRaises(ValueError):
                    u.remove_manager_system_backups()
                self.assertTrue(copied.exists())
                bad.unlink()
                u.remove_manager_system_backups()
                self.assertFalse(folder.parent.exists())

    def test_rdp_backup_partial_and_unsafe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'rdp-apt-backups'
            directory.mkdir(mode=0o700)
            with patch.object(u,'LEDGER',root/'changes.json'):
                self.assertTrue(u.validate_retained_backups())
                folder=directory/'apt-test1234'
                folder.mkdir(mode=0o700)
                partial=folder/'.x4-rdp-test1234'
                partial.write_text('partial backup')
                partial.chmod(0o600)
                self.assertTrue(u.validate_retained_backups())
                partial.chmod(0o644)
                with self.assertRaises(ValueError):
                    u.validate_retained_backups()
                partial.chmod(0o600)
                partial.unlink()
                folder.rmdir()
                directory.rmdir()
                directory.symlink_to(root)
                with self.assertRaises(ValueError):
                    u.validate_retained_backups()


if __name__=='__main__':unittest.main()
