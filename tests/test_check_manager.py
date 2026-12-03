import unittest
from scripts import check_manager as smoke


class SmokeTest(unittest.TestCase):
    def fetch(self, path, kind):
        if kind == "html":
            return '<div>Version 0.22.0</div><select id="mobile-menu"></select>'
        data = {
            "/api/system": {"version": "0.22.0"},
            "/api/settings": {"model": "x4-plus", "online": False},
            "/api/hardware": {"hardware_compatible": False, "snapshot": {}, "status": "identity_match"},
            "/api/configuration": {"main": "printer.cfg", "items": [{"path": "printer.cfg", "editable": True}], "truncated": False},
            "/api/configuration/check?mode=current": {"can_apply": False, "issues": [], "passed": True},
            "/api/configuration/preflight": {"can_apply": False, "checks": [{"ok": True}], "preliminary_passed": True},
            "/api/configuration/history": {"items": []},
            "/api/packages": {"items": []},
            "/api/device/firmware": {"flash_available": False, "controllers": [{}], "state": "ready"},
            "/api/device/display": {"replace_available": False, "services": [{"name": "makerbase-client", "ActiveState": "active"}]},
            "/api/system/updates": {"can_update": False, "cached_only": True, "status_available": True},
            "/api/feedback": {"enabled": False, "automatic": False},
            "/api/diagnostics/software": {"manager_version": "0.22.0"},
            "/api/maintenance": {"groups": [{}], "can_apply": False, "can_restart": False,
                "can_flash": False, "can_install": False, "can_update": False},
        }
        return data[path]

    def test_all_pass(self):
        rows = smoke.check("0.22.0", self.fetch)
        self.assertEqual(len(rows), 27)
        self.assertEqual({r["state"] for r in rows}, {"PASS"})

    def test_expected_version(self):
        rows = smoke.check("0.23.0", self.fetch)
        self.assertEqual(rows[0]["state"], "FAIL")

    def test_review_is_not_pass(self):
        def fetch(path, kind):
            if path == "/api/hardware":
                return {"hardware_compatible": False, "snapshot": {}, "status": "mcu_match_only"}
            return self.fetch(path, kind)
        rows = smoke.check("0.22.0", fetch)
        self.assertEqual([r["check"] for r in rows if r["state"] == "REVIEW"], ["Hardware"])

    def test_does_not_leak_exception(self):
        def fetch(path, kind):
            raise ValueError("private serial and config data")
        rows = smoke.check("0.22.0", fetch)
        self.assertEqual({r["state"] for r in rows}, {"FAIL"})
        self.assertNotIn("private serial", str(rows))

    def test_unexpected_authorization_is_failure(self):
        def fetch(path, kind):
            if path == "/api/device/firmware":
                return {"flash_available": True, "controllers": [], "state": "ready"}
            return self.fetch(path, kind)
        rows = smoke.check("0.22.0", fetch)
        self.assertIn("MCU page API", [r["check"] for r in rows if r["state"] == "FAIL"])
