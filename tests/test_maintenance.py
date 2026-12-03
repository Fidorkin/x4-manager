import unittest
from unittest.mock import patch
from app import app
from modules import maintenance as m


class MaintenanceTest(unittest.TestCase):
    def test_all_observations_never_authorize(self):
        with patch.object(m.network_settings, "load_settings", return_value={"model": "x4-plus"}):
            patches = [patch.object(m, name, return_value=[m.row(name, m.PASS)])
                       for name in ("identity", "runtime", "configuration", "loaded", "updates", "disk")]
            for p in patches:
                p.start()
                self.addCleanup(p.stop)
            r = m.report("0.26.0")
        self.assertTrue(r["observation_passed"])
        self.assertEqual(len(r["groups"]), 6)
        for k in ("can_apply", "can_restart", "can_flash", "can_install", "can_update", "hardware_compatible"):
            self.assertIs(r[k], False)

    def test_unknown_data(self):
        def unavailable():
            raise OSError()
        self.assertEqual(m.guarded(unavailable), [m.row("maintenance_unavailable", m.UNKNOWN)])

    def test_no_drafts_not_failure(self):
        with patch.object(m.config_check, "inspect_configs", return_value={"passed": True, "issues": []}), \
             patch.object(m.preflight, "drafts", return_value=[]):
            r = m.configuration()
        self.assertEqual([x["status"] for x in r], [m.PASS, m.NA])

    def test_stale_draft_and_issues(self):
        with patch.object(m.config_check, "inspect_configs", side_effect=[
            {"passed": True, "issues": []}, {"passed": False, "issues": [{}], "files": ["a.cfg"]}]), \
             patch.object(m.preflight, "drafts", return_value=[{"path": "a.cfg", "stale": True}]):
            self.assertEqual([x["status"] for x in m.configuration()], [m.PASS, m.REVIEW, m.REVIEW])

    def test_unknown_update_busy_state(self):
        with patch.object(m.system_updates, "report", return_value={"busy": None, "status_available": True, "items": []}):
            self.assertEqual(m.updates("0.26.0")[0]["status"], m.UNKNOWN)

    def test_runtime_heater_blocks(self):
        with patch.object(m.preflight, "runtime", return_value=[{"key": "preflight_heater", "ok": False, "detail": {"name": "extruder"}}]):
            self.assertEqual(m.runtime()[0]["status"], m.REVIEW)

    def test_model_changed_during_check(self):
        with patch.object(m.network_settings, "load_settings", side_effect=[{"model": "x4-plus"}, {"model": "x4-pro"}]), \
             patch.object(m, "guarded", return_value=[m.row("test", m.PASS)]):
            r = m.report("0.26.0")
        self.assertFalse(r["observation_passed"])
        self.assertEqual(r["review_count"], 1)

    @patch("app.maintenance.report", return_value={"can_apply": False})
    def test_api_read_only(self, report):
        c = app.test_client()
        self.assertEqual(c.get("/maintenance").status_code, 200)
        self.assertEqual(c.get("/api/maintenance").json, {"can_apply": False})
        self.assertEqual(c.post("/api/maintenance", json={}).status_code, 405)
