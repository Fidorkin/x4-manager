import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import config_editor as ed, config_history as history, config_plan as plan


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "cfg"
        self.root.mkdir()
        self.main = self.root / "printer.cfg"
        self.original = "[printer]\n[mcu]\n[stepper_x]\n[stepper_y]\n[stepper_z]\n"
        self.main.write_text(self.original)
        self.patches = [
            patch.object(ed, "DRAFT_DIR", self.base / "drafts"),
            patch.object(history, "ROOT", self.base / "journal"),
            patch.object(ed.hardware, "moonraker", return_value={"config_file": str(self.main), "state": "ready"}),
            patch.object(plan.network_settings, "load_settings", return_value={"model": "x4-plus"}),
            patch.object(plan.hardware, "load_passport", return_value={"model": "x4-plus"})
        ]
        for p in self.patches:
            p.start()
        self.proposed = self.original + "# changed\n"
        d = ed.get_document("printer.cfg")
        ed.change_draft({"action": "save", "path": d["path"], "root": d["root"],
                         "base_sha": d["base_sha"], "revision": None, "text": self.proposed})
        self.token = plan.report()["token"]

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def test_register_deduplicates(self):
        d = history.register(self.token)
        self.assertEqual(history.register(self.token)["id"], d["id"])
        self.assertEqual(len(history.inventory()["items"]), 1)
        self.assertEqual(self.main.read_text(), self.original)

    def test_observe_original_and_proposed(self):
        d = history.register(self.token)
        self.assertEqual(history.observe(d["id"])["observation"]["outcome"], "history_pending")
        self.main.write_text(self.proposed)
        o = history.observe(d["id"])["observation"]
        self.assertEqual(o["outcome"], "history_matches")
        self.assertFalse(o["loaded_config_verified"])
        self.assertEqual(self.main.read_text(), self.proposed)

    def test_unexpected_changes(self):
        d = history.register(self.token)
        (self.root / "new.cfg").write_text("# new")
        self.assertEqual(history.observe(d["id"])["observation"]["outcome"], "history_mismatch")

    def test_changed_context(self):
        d = history.register(self.token)
        with patch.object(plan.network_settings, "load_settings", return_value={"model": "x4-pro"}):
            with self.assertRaises(ed.EditorError):
                history.observe(d["id"])

    def test_delete_only_journal(self):
        d = history.register(self.token)
        history.change({"action": "delete", "id": d["id"], "confirm": True})
        self.assertFalse(history.inventory()["items"])
        self.assertEqual(self.main.read_text(), self.original)
        self.assertTrue(ed.get_document("printer.cfg")["has_draft"])

    def test_stale_plan_and_path(self):
        self.main.write_text("# external")
        with self.assertRaises(ed.EditorError):
            history.register(self.token)
        with self.assertRaises(ed.EditorError):
            history.delete("../printer")

    def test_cross_site(self):
        response = app.test_client().post("/api/configuration/history", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
