import unittest
from unittest.mock import patch
from modules import preflight
from app import app


def status():
    return {"webhooks": {"state": "ready"}, "print_stats": {"state": "standby"},
            "idle_timeout": {"state": "Idle"}, "virtual_sdcard": {"is_active": False},
            "pause_resume": {"is_paused": False},
            "heaters": {"available_heaters": ["extruder", "heater_bed"]},
            "extruder": {"temperature": 30, "target": 0, "power": 0},
            "heater_bed": {"temperature": 25, "target": 0, "power": 0}}


NAMES = ["extruder", "heater_bed"]
QUEUE = {"queue_state": "ready", "queued_jobs": []}


class PreflightTest(unittest.TestCase):
    def assess(self, data=None, names=NAMES, queue=QUEUE):
        return {c["key"]: c["ok"] for c in preflight.assess_runtime(data if data is not None else status(), names, queue)}

    def test_idle_cool_empty(self):
        self.assertTrue(all(self.assess().values()))

    def test_print_and_pause(self):
        data = status()
        data["print_stats"]["state"] = "printing"
        data["pause_resume"]["is_paused"] = True
        data["virtual_sdcard"]["is_active"] = True
        r = self.assess(data)
        for key in ("preflight_print", "preflight_pause", "preflight_sd"):
            self.assertFalse(r[key])

    def test_missing_and_unknown(self):
        self.assertFalse(any(self.assess({}, None, {}).values()))

    def test_queue(self):
        self.assertFalse(self.assess(queue={"queue_state": "ready", "queued_jobs": [{}]})["preflight_queue"])
        self.assertFalse(self.assess(queue={"queue_state": "starting", "queued_jobs": []})["preflight_queue"])

    def test_heater_temperature_target_power(self):
        for key, value in (("temperature", 51), ("target", 10), ("power", 0.1), ("temperature", float("nan")), ("target", False)):
            data = status()
            data["heater_bed"][key] = value
            self.assertTrue(any(not c["ok"] for c in preflight.assess_runtime(data, NAMES, QUEUE) if c["key"] == "preflight_heater"))

    def test_heater_list_changed(self):
        self.assertFalse(self.assess(names=["extruder"])["preflight_heaters"])

    def test_ready_is_not_idle(self):
        data = status()
        data["idle_timeout"]["state"] = "Ready"
        self.assertFalse(self.assess(data)["preflight_idle"])

    @patch("modules.preflight.runtime", return_value=[])
    @patch("modules.preflight.config_check.inspect_configs", return_value={"files": ["printer.cfg"], "passed": True, "issues": []})
    @patch("modules.preflight.drafts", return_value=[{"path": "printer.cfg", "stale": False}])
    @patch("modules.preflight.hardware.report", return_value={"status": "identity_match"})
    @patch("modules.preflight.network_settings.load_settings", return_value={"model": "x4-plus"})
    def test_never_authorizes(self, settings, identity, drafts, check, runtime):
        r = preflight.report()
        self.assertTrue(r["preliminary_passed"])
        self.assertFalse(r["can_apply"])

    @patch("app.preflight.report", return_value={"can_apply": False})
    def test_route_read_only(self, report):
        client = app.test_client()
        self.assertEqual(client.get("/api/configuration/preflight").json, {"can_apply": False})
        self.assertEqual(client.post("/api/configuration/preflight", json={}).status_code, 405)
