import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules import network_settings as settings


class NetworkSettingsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config" / "network.json"
        self.patcher = patch.object(settings, "SETTINGS_FILE", self.path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def test_default_offline(self):
        self.assertEqual(settings.load_settings(), {"online": False, "model": ""})

    def test_roundtrip(self):
        data = {"online": True, "model": "x4-plus"}
        settings.save_settings(data)
        self.assertEqual(settings.load_settings(), data)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_invalid_fails_closed(self):
        self.path.parent.mkdir()
        self.path.write_text('{"online": "true", "model": "x4-plus"}')
        self.assertFalse(settings.load_settings()["online"])

    def test_invalid_model(self):
        with self.assertRaises(ValueError):
            settings.save_settings({"online": True, "model": "../x4-pro"})
