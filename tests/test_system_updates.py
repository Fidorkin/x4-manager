import unittest
from unittest.mock import patch
from app import app
from modules import system_updates as u


def cached():
    return {"busy": False, "version_info": {
        "system": {"package_count": 2, "package_list": ["a", "b"]},
        "klipper": {"configured_type": "git_repo", "is_valid": True, "is_dirty": False,
                    "version": "v1", "remote_version": "v2"},
        "moonraker": {"configured_type": "git_repo", "is_valid": True, "is_dirty": False,
                      "version": "v1", "remote_version": "v1"},
        "fluidd": {"configured_type": "web", "is_valid": True, "version": "v1", "remote_version": "v2"}}}


class SystemUpdatesTest(unittest.TestCase):
    def states(self, status):
        return {r["name"]: r["state"] for r in u.assess(status, {}, True)["items"]}

    def test_cached_differences(self):
        r = self.states(cached())
        self.assertEqual(r["system"], "system_update_candidates")
        self.assertEqual(r["klipper"], "system_update_different")
        self.assertEqual(r["moonraker"], "system_update_same")

    def test_dirty_and_warnings(self):
        s = cached()
        s["version_info"]["klipper"]["is_dirty"] = True
        s["version_info"]["fluidd"]["warnings"] = ["invalid source"]
        self.assertEqual(self.states(s)["klipper"], "system_update_review")
        self.assertEqual(self.states(s)["fluidd"], "system_update_review")

    def test_busy_and_unknown(self):
        s = cached()
        s["busy"] = True
        self.assertEqual(self.states(s)["klipper"], "system_update_busy")
        self.assertEqual(set(self.states({}).values()), {"system_update_unknown"})

    def test_no_validity_not_ready(self):
        s = cached()
        del s["version_info"]["klipper"]["is_valid"]
        self.assertEqual(self.states(s)["klipper"], "system_update_unknown")

    def test_different_hash(self):
        s = cached()
        s["version_info"]["moonraker"].update(current_hash="a", remote_hash="b")
        self.assertEqual(self.states(s)["moonraker"], "system_update_different")

    @patch("modules.system_updates.network_settings.load_settings", return_value={"online": False})
    @patch("modules.system_updates.hardware.moonraker")
    def test_offline_cached_only(self, moon, settings):
        moon.side_effect = [{"software_version": "v1"}, {"components": ["update_manager"]}, cached()]
        r = u.report("0.18.0")
        self.assertFalse(r["can_update"])
        self.assertFalse(r["online"])
        self.assertEqual([c.args[0] for c in moon.call_args_list],
            ["/printer/info", "/server/info", "/machine/update/status?refresh=false"])

    @patch("modules.system_updates.network_settings.load_settings", return_value={"online": False})
    @patch("modules.system_updates.hardware.moonraker")
    def test_absent_component(self, moon, settings):
        moon.side_effect = [{}, {"components": []}]
        self.assertFalse(u.report("0.18.0")["status_available"])
        self.assertEqual(moon.call_count, 2)

    @patch("app.system_updates.report", return_value={"can_update": False})
    def test_read_only_route(self, report):
        client = app.test_client()
        self.assertEqual(client.get("/api/system/updates").json, {"can_update": False})
        self.assertEqual(client.post("/api/system/updates", json={}).status_code, 405)
