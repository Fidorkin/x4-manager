import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from modules import manager_installer as installer


def source(version):
    return {"app.py": ('VERSION = "' + version + '"\n').encode(),
            "modules/__init__.py": b"", "templates/index.html": b"",
            "static/style.css": b"", "scripts/set_password.py": b"",
            "tests/test_sample.py": b""}


class InstallerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.target = Path(self.temp.name) / "manager"
        installer.materialize(source("0.14.0"), self.target)
        (self.target / "config").mkdir()
        (self.target / "config/network.json").write_text("unchanged")
        (self.target / "venv").mkdir()
        self.start, self.stop = Mock(), Mock()

    def tearDown(self):
        self.temp.cleanup()

    def check(self, version):
        return installer.version_at(self.target / "app.py") == version

    def test_switch_preserves_runtime(self):
        installer.switch(self.target, source("0.15.0"), "0.14.0", "0.15.0",
                         self.start, self.stop, self.check)
        self.assertTrue(self.check("0.15.0"))
        self.assertEqual((self.target / "config/network.json").read_text(), "unchanged")
        self.assertTrue((self.target / "venv").is_dir())
        self.assertFalse(installer.transaction_path(self.target).exists())

    def test_health_failure_restores_old(self):
        with self.assertRaises(installer.InstallError):
            installer.switch(self.target, source("0.15.0"), "0.14.0", "0.15.0",
                             self.start, self.stop, lambda v: v == "0.14.0")
        self.assertTrue(self.check("0.14.0"))
        self.assertFalse(installer.transaction_path(self.target).exists())

    def test_existing_transaction_blocks(self):
        installer.transaction_path(self.target).mkdir()
        with self.assertRaises(installer.InstallError):
            installer.switch(self.target, source("0.15.0"), "0.14.0", "0.15.0",
                             self.start, self.stop, self.check)
        self.stop.assert_not_called()

    def test_wrong_version_blocks(self):
        with self.assertRaises(installer.InstallError):
            installer.switch(self.target, source("0.15.0"), "0.13.0", "0.15.0",
                             self.start, self.stop, self.check)
        self.stop.assert_not_called()

    def test_manual_recovery_after_partial_switch(self):
        t = installer.transaction_path(self.target)
        t.mkdir()
        (t / "old").mkdir()
        installer.write_json(t / "state.json", {"schema": 1, "phase": "switching",
                             "old_version": "0.14.0", "new_version": "0.15.0"})
        installer.move(self.target / "app.py", t / "old/app.py")
        (self.target / "app.py").write_text('VERSION = "0.15.0"\n')
        installer.rollback(self.target, t, self.start, self.stop, self.check)
        self.assertTrue(self.check("0.14.0"))

    def test_symlink_blocks(self):
        (self.target / "app.py").unlink()
        (self.target / "app.py").symlink_to("/tmp")
        with self.assertRaises(installer.InstallError):
            installer.switch(self.target, source("0.15.0"), "0.14.0", "0.15.0",
                             self.start, self.stop, self.check)
        self.stop.assert_not_called()
