import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import config_editor as ed, config_check as check


class ConfigCheckTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "cfg"
        self.root.mkdir()
        self.main = self.root / "printer.cfg"
        self.patches = [
            patch.object(ed, "DRAFT_DIR", Path(self.temp.name) / "drafts"),
            patch.object(ed.hardware, "moonraker", return_value={"config_file": str(self.main)})
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def test_includes_and_macros(self):
        self.main.write_text("[include macros/*.cfg]\n[printer]\n")
        (self.root / "macros").mkdir()
        (self.root / "macros" / "test.cfg").write_text("[gcode_macro TEST]\ngcode:\n    G4 P1\n")
        r = check.inspect_configs()
        self.assertTrue(r["passed"])
        self.assertEqual(r["macros"], 1)
        self.assertEqual(len(r["files"]), 2)
        self.assertFalse(r["can_apply"])

    def test_missing_and_cycle(self):
        self.main.write_text("[include missing.cfg]\n[include printer.cfg]\n")
        r = check.inspect_configs()
        self.assertFalse(r["passed"])
        self.assertIn("check_cycle", [i["code"] for i in r["issues"]])
        self.assertIn("check_include_missing", [i["code"] for i in r["issues"]])

    def test_parent_path_not_followed(self):
        self.main.write_text("[include ../secret.cfg]\n")
        self.assertIn("check_include_unsupported", [i["code"] for i in check.inspect_configs()["issues"]])

    def test_saved_draft_only(self):
        self.main.write_text("[printer]\n")
        doc = ed.get_document("printer.cfg")
        ed.change_draft({"action": "save", "path": doc["path"], "root": doc["root"],
                         "base_sha": doc["base_sha"], "revision": doc["revision"],
                         "text": "[include missing.cfg]\n"})
        self.assertTrue(check.inspect_configs()["passed"])
        self.assertFalse(check.inspect_configs(True)["passed"])
        self.assertEqual(self.main.read_text(), "[printer]\n")

    def test_duplicate_warning(self):
        self.main.write_text("[printer]\n[printer]\n")
        r = check.inspect_configs()
        self.assertTrue(r["passed"])
        self.assertIn("check_duplicate_section", [i["code"] for i in r["issues"]])
