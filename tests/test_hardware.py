import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import hardware


def snapshot(serial="test-a", host_serial="", ready=True):
    primary = {"vid": "1d50", "pid": "614e", "serial": serial}
    return {"host": {"model": "Makerbase mks-pi", "serial": host_serial},
            "devices": [primary], "primary": primary if ready else None,
            "klipper_state": "ready" if ready else "error",
            "configured_serial": "/dev/serial/by-id/test",
            "config_file": "", "axes": {}}


class HardwareTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config" / "hardware.json"
        self.p = patch.object(hardware, "PASSPORT_FILE", self.path)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.temp.cleanup()

    def test_confirm_and_compare(self):
        with patch.object(hardware, "collect", return_value=snapshot()):
            initial = hardware.report("x4-plus")
            self.assertEqual(initial["status"], "identity_unconfirmed")
            self.assertFalse(self.path.exists())
            confirmed = hardware.confirm("x4-plus", initial["token"])
            self.assertEqual(confirmed["status"], "mcu_match_only")
            self.assertFalse(confirmed["hardware_compatible"])
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with patch.object(hardware, "collect", return_value=snapshot("test-b")):
            changed = hardware.report("x4-plus")
            self.assertEqual(changed["status"], "identity_changed")
            self.assertIn("mcu_changed", changed["reasons"])
            self.assertIn("previous_mcu_missing", changed["reasons"])
            with self.assertRaises(ValueError):
                hardware.confirm("x4-plus", initial["token"])

    def test_full_identifier_match_not_compatibility(self):
        with patch.object(hardware, "collect", return_value=snapshot(host_serial="host-a")):
            initial = hardware.report("x4-plus")
            self.assertEqual(hardware.confirm("x4-plus", initial["token"])["status"], "identity_match")
            self.assertFalse(hardware.report("x4-plus")["hardware_compatible"])
        with patch.object(hardware, "collect", return_value=snapshot(host_serial="host-b")):
            self.assertIn("host_changed", hardware.report("x4-plus")["reasons"])

    def test_not_ready_or_unselected(self):
        self.assertFalse(hardware.assess(snapshot(ready=False), "x4-plus", None)["can_confirm"])
        self.assertFalse(hardware.assess(snapshot(), "", None)["can_confirm"])

    def test_model_change(self):
        s = snapshot()
        p = {"model": "x4-plus", "host": s["host"], "primary": s["primary"]}
        self.assertEqual(hardware.assess(s, "x4-pro", p)["status"], "identity_changed")

    def test_corrupt_passport(self):
        self.path.parent.mkdir()
        self.path.write_text("invalid json")
        self.assertIsNone(hardware.load_passport())

    def test_primary_uses_configured_path(self):
        d = {"vid": "1d50", "pid": "614e", "serial": "a", "by_id": "/dev/serial/by-id/a"}
        with patch.object(hardware, "inventory", return_value=[d]), \
                patch.object(hardware, "moonraker", side_effect=[
                    {"state": "ready"},
                    {"status": {"configfile": {"settings": {"mcu": {"serial": "/dev/serial/by-id/b"}}}}}
                ]):
            self.assertIsNone(hardware.collect()["primary"])
