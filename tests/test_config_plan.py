import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import config_editor as ed, config_plan as plan


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "cfg"
        self.root.mkdir()
        self.main = self.root / "printer.cfg"
        self.main.write_text("[printer]\n[mcu]\n[stepper_x]\n[stepper_y]\n[stepper_z]\n")
        self.extra = self.root / "extra.cfg"
        self.extra.write_text("# extra\n")
        self.patches = [
            patch.object(ed, "DRAFT_DIR", self.base / "drafts"),
            patch.object(ed.hardware, "moonraker", return_value={"config_file": str(self.main)}),
            patch.object(plan.network_settings, "load_settings", return_value={"model": "x4-plus"}),
            patch.object(plan.hardware, "load_passport", return_value={"model": "x4-plus"})
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def save(self, name="printer.cfg", text=None):
        d = ed.get_document(name)
        return ed.change_draft({"action": "save", "path": name, "root": d["root"],
                                "revision": d["revision"], "base_sha": d["base_sha"],
                                "text": text if text is not None else d["text"] + "# changed\n"})

    def test_plan_and_export(self):
        before = self.main.read_bytes()
        self.save()
        p = plan.report()
        self.assertTrue(p["can_export"])
        self.assertFalse(p["can_apply"])
        self.assertEqual(len(p["manifest"]["changes"]), 1)
        self.assertEqual(p["token"], plan.report()["token"])
        with zipfile.ZipFile(plan.export(p["token"])) as z:
            self.assertEqual(set(z.namelist()), {"manifest.json", "drafts/printer.cfg"})
            self.assertEqual(json.loads(z.read("manifest.json")), p["manifest"])
            self.assertEqual(z.read("drafts/printer.cfg"), before + b"# changed\n")
        self.assertEqual(self.main.read_bytes(), before)

    def test_changed_unedited_file(self):
        self.save()
        token = plan.report()["token"]
        self.extra.write_text("# external\n")
        with self.assertRaises(ed.EditorError):
            plan.verify(token)

    def test_changed_draft(self):
        self.save()
        token = plan.report()["token"]
        self.save()
        with self.assertRaises(ed.EditorError):
            plan.verify(token)

    def test_stale_live(self):
        self.save()
        self.main.write_text("# external\n")
        with self.assertRaises(ed.EditorError):
            plan.report()

    def test_empty_and_unincluded(self):
        self.assertIn("plan_empty", plan.report()["reasons"])
        self.save("extra.cfg")
        p = plan.report()
        self.assertIn("plan_not_included", p["reasons"])
        with self.assertRaises(ed.EditorError):
            plan.export(p["token"])

    def test_removed_source(self):
        self.save()
        self.main.unlink()
        with self.assertRaises(ed.EditorError):
            plan.report()

    def test_routes(self):
        client = app.test_client()
        self.assertEqual(client.post("/api/configuration/plan", json={"action": "export"},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.assertFalse(client.get("/api/configuration/plan").json["can_apply"])
