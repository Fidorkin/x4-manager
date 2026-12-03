import unittest
from unittest.mock import patch
from app import app
from modules import emmc_transfer as t, hardware


def usb(serial):
    return {"vid": "1d50", "pid": "614e", "serial": serial,
            "by_id": "/dev/serial/by-id/" + serial}


def observation(devices, primary=None, model="x4-plus", host_serial="host-a",
                configured="/dev/serial/by-id/old", ready=True, saved=True):
    p = {"model": "x4-plus", "host": {"model": "test", "serial": "host-a"},
         "primary": hardware.identity(usb("old"))} if saved else None
    s = {"host": {"model": "test", "serial": host_serial}, "devices": devices,
         "primary": hardware.identity(primary) if primary else None,
         "configured_serial": configured, "klipper_state": "ready" if ready else "error"}
    return hardware.assess(s, model, p)


class TransferTest(unittest.TestCase):
    def value(self, r, key):
        return next(c["value"] for c in r["checks"] if c["key"] == key)

    def test_same_identity_not_proof(self):
        r = t.assess(observation([usb("old")], usb("old")))
        self.assertEqual(r["situation"], "transfer_identity_match")
        for key in ("physical_model_detected", "transfer_confirmed", "hardware_compatible",
                    "can_apply", "can_flash", "can_restart"):
            self.assertFalse(r[key])
        self.assertIsNone(r["firmware_required"])

    def test_new_usb_without_klipper(self):
        r = t.assess(observation([usb("new")], ready=False, configured=""))
        self.assertEqual(r["situation"], "transfer_possible_change")
        self.assertEqual(self.value(r, "transfer_previous_mcu"), "transfer_not_seen")
        self.assertIsNone(self.value(r, "transfer_configured_port"))
        self.assertFalse(r["candidates"][0]["configured"])
        self.assertEqual(r["steps"][0]["key"], "transfer_step_stop")

    def test_old_present_but_port_changed(self):
        r = t.assess(observation([usb("old"), usb("other")], configured="/dev/serial/by-id/other",
                                 primary=usb("other")))
        self.assertEqual(self.value(r, "transfer_previous_mcu"), "transfer_present")
        self.assertEqual(self.value(r, "transfer_configured_port"), "transfer_present")
        self.assertTrue(r["candidates"][1]["configured"])
        self.assertEqual(r["situation"], "transfer_possible_change")

    def test_no_passport(self):
        r = t.assess(observation([usb("new")], saved=False))
        self.assertEqual(r["situation"], "transfer_no_baseline")
        self.assertIsNone(self.value(r, "transfer_previous_mcu"))

    def test_multiple_candidates_not_autoselected(self):
        r = t.assess(observation([usb("a"), usb("b")], ready=False))
        self.assertEqual(len(r["candidates"]), 2)
        self.assertTrue(all(not c["configured"] for c in r["candidates"]))
        self.assertFalse(r["can_flash"])

    def test_duplicate_identity_is_ambiguous(self):
        r = t.assess(observation([usb("old"), usb("old")]))
        self.assertEqual(self.value(r, "transfer_previous_mcu"), "transfer_multiple")
        self.assertEqual(self.value(r, "transfer_configured_port"), "transfer_multiple")

    def test_model_selection_not_detected_model(self):
        r = t.assess(observation([usb("old")], usb("old"), model="x4-pro"))
        self.assertEqual(r["situation"], "transfer_possible_change")
        self.assertEqual(self.value(r, "transfer_saved_model"), "x4-plus")
        self.assertFalse(r["physical_model_detected"])

    def test_host_missing(self):
        r = t.assess(observation([usb("old")], usb("old"), host_serial=""))
        self.assertIsNone(self.value(r, "transfer_host_serial"))
        self.assertEqual(r["situation"], "transfer_unresolved")

    @patch("app.hardware.report")
    @patch("app.network_settings.load_settings", return_value={"model": "x4-plus"})
    def test_api_contains_assessment(self, settings, report):
        report.return_value = observation([usb("new")], ready=False)
        r = app.test_client().get("/api/hardware")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json["transfer"]["can_flash"])
