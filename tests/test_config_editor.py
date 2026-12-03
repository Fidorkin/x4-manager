import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import config_editor as ed


class ConfigEditorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "klipper"
        self.root.mkdir()
        self.main = self.root / "printer.cfg"
        self.main.write_text("[gcode_macro TEST]\ngcode:\n    G4 P1\n")
        self.patches = [
            patch.object(ed, "DRAFT_DIR", self.base / "drafts"),
            patch.object(ed.hardware, "moonraker", return_value={"config_file": str(self.main)})
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def save(self, doc, text):
        return ed.change_draft({"action": "save", "path": doc["path"],
                                "root": doc["root"], "base_sha": doc["base_sha"],
                                "revision": doc["revision"], "text": text})

    def test_inventory_and_macros(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "extra.cfg").write_text("# test")
        (self.root / "not.cfg.bak").write_text("skip")
        self.assertEqual([x["path"] for x in ed.list_configs()["items"]],
                         ["printer.cfg", "sub/extra.cfg"])
        self.assertEqual(ed.get_document("printer.cfg")["macros"], ["TEST"])

    def test_draft_does_not_change_live_file(self):
        original = self.main.read_bytes()
        doc = ed.get_document("printer.cfg")
        saved = self.save(doc, "[gcode_macro NEW]\ngcode:\n    G4 P2\n")
        self.assertTrue(saved["has_draft"])
        self.assertIn("+[gcode_macro NEW]", saved["diff"])
        self.assertEqual(self.main.read_bytes(), original)
        result = ed.change_draft({"action": "discard", "path": saved["path"],
                                  "root": saved["root"], "revision": saved["revision"]})
        self.assertFalse(result["has_draft"])
        self.assertEqual(self.main.read_bytes(), original)

    def test_traversal_and_symlinks(self):
        outside = self.base / "outside.cfg"
        outside.write_text("outside")
        (self.root / "link.cfg").symlink_to(outside)
        (self.root / "linkdir").symlink_to(self.base, target_is_directory=True)
        for name in ("../outside.cfg", str(outside), "link.cfg", "linkdir/outside.cfg"):
            with self.subTest(name=name), self.assertRaises(ed.EditorError):
                ed.get_document(name)
        self.assertEqual([x["path"] for x in ed.list_configs()["items"]], ["printer.cfg"])

    def test_stale_live_and_concurrent_drafts(self):
        old = ed.get_document("printer.cfg")
        first = self.save(old, "draft 1")
        with self.assertRaises(ed.EditorError):
            self.save(old, "draft 2")
        self.main.write_text("external change")
        stale = ed.get_document("printer.cfg")
        self.assertTrue(stale["stale"])
        with self.assertRaises(ed.EditorError):
            self.save(stale, "draft 3")
        self.assertEqual(self.main.read_text(), "external change")
        self.assertEqual(stale["revision"], first["revision"])

    def test_limits(self):
        with self.assertRaises(ed.EditorError):
            self.save(ed.get_document("printer.cfg"), "a" * (ed.MAX_BYTES + 1))
        self.main.write_bytes(b"\xff")
        with self.assertRaises(ed.EditorError):
            ed.get_document("printer.cfg")

    def test_no_moonraker_path(self):
        with patch.object(ed.hardware, "moonraker", return_value={}):
            with self.assertRaises(ed.EditorError):
                ed.list_configs()
