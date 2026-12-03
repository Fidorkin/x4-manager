import unittest
from unittest.mock import patch
from app import app
from modules import klipper_validation as k


def observation(config=None, pending=False, warnings=None):
    if config is None:
        config = {"printer": {"max_velocity": "300"}}
    server = {"klippy_state": "ready", "klippy_connected": True}
    return k.assess(server, {"state": "ready"}, {"webhooks": {"state": "ready"},
        "configfile": {"config": config, "save_config_pending": pending,
                       "warnings": [] if warnings is None else warnings}}, server)


class KlipperValidationTest(unittest.TestCase):
    def test_read_only_observation(self):
        r = observation()
        self.assertTrue(r["observation_passed"])
        self.assertFalse(r["loaded_config_verified"])
        self.assertFalse(r["can_restart"])
        self.assertFalse(r["restart_observed"])

    def test_fingerprint_order_independent(self):
        a = {"printer": {"x": "1", "y": "2"}, "mcu": {"serial": "test"}}
        b = {"mcu": {"serial": "test"}, "printer": {"y": "2", "x": "1"}}
        self.assertEqual(k.fingerprint(a), k.fingerprint(b))
        self.assertNotEqual(k.fingerprint(a), k.fingerprint({"printer": {"x": "2"}}))
        self.assertIsNone(k.fingerprint({"printer": {"x": 1}}))

    def test_pending_or_warning_blocks(self):
        self.assertFalse(observation(pending=True)["observation_passed"])
        self.assertFalse(observation(warnings=[{"type": "test"}])["observation_passed"])

    def test_missing_data_blocks(self):
        self.assertFalse(k.assess({}, {}, {}, {})["observation_passed"])

    def test_disagreeing_state_blocks(self):
        server = {"klippy_state": "ready", "klippy_connected": True}
        result = k.assess(server, {"state": "ready"}, {"webhooks": {"state": "ready"}},
                          {"klippy_state": "disconnected", "klippy_connected": False})
        self.assertFalse(result["observation_passed"])

    def test_simulated_restart_match(self):
        old = observation()
        new = observation({"printer": {"max_velocity": "250"}})
        self.assertEqual(k.simulated_restart([{"ok": True}], old, new["loaded_sha256"],
            [{"state": "startup"}, new]), "observed_match")

    def test_ready_alone_not_restart(self):
        old = observation()
        self.assertEqual(k.simulated_restart([{"ok": True}], old, old["loaded_sha256"], [old]*20), "timeout")

    def test_simulated_failure_and_mismatch(self):
        old = observation()
        checks = [{"ok": True}]
        self.assertEqual(k.simulated_restart(checks, old, old["loaded_sha256"],
            [{"state": "error"}]), "failed")
        self.assertEqual(k.simulated_restart(checks, old, "a"*64,
            [{"server_state": "disconnected"}, old]), "mismatch")

    def test_simulated_preflight_block(self):
        old = observation()
        self.assertEqual(k.simulated_restart([{"ok": False}], old, old["loaded_sha256"], []), "blocked")

    @patch("modules.klipper_validation.hardware.moonraker")
    def test_read_only_api(self, moon):
        moon.return_value = {}
        client = app.test_client()
        self.assertEqual(client.get("/api/configuration/loaded").status_code, 200)
        self.assertEqual(client.post("/api/configuration/loaded", json={}).status_code, 405)
        self.assertEqual([c.args[0] for c in moon.call_args_list],
            ["/server/info", "/printer/info", "/printer/objects/query?configfile=&webhooks=", "/server/info"])
