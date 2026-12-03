import unittest
from unittest.mock import patch
from modules import device_info
from app import app


class DeviceInfoTest(unittest.TestCase):
    @patch("modules.device_info.hardware.inventory", return_value=[])
    @patch("modules.device_info.hardware.moonraker", side_effect=[
        {"software_version": "test", "state": "ready"},
        {"objects": ["mcu", "mcu extra", "toolhead"]},
        {"status": {"mcu": {"mcu_version": "test", "mcu_constants": {"MCU": "stm32"}}}}
    ])
    def test_firmware(self, moon, inventory):
        result = device_info.firmware()
        self.assertEqual(len(result["controllers"]), 2)
        self.assertEqual(result["controllers"][0]["type"], "stm32")
        self.assertFalse(result["flash_available"])
        self.assertEqual(moon.call_count, 3)

    @patch("modules.device_info.service_state", return_value={"ActiveState": "active"})
    def test_display(self, service):
        result = device_info.display()
        self.assertEqual(len(result["services"]), 5)
        self.assertFalse(result["replace_available"])

    def test_pages(self):
        client = app.test_client()
        self.assertEqual(client.get("/firmware").status_code, 200)
        self.assertEqual(client.get("/display").status_code, 200)
        self.assertEqual(client.get("/api/configuration/check?mode=bad").status_code, 400)

    @patch("app.config_check.inspect_configs", return_value={"passed": True})
    def test_check_route(self, inspect):
        self.assertEqual(app.test_client().get("/api/configuration/check?mode=drafts").json, {"passed": True})
        inspect.assert_called_once_with(True)
