import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import config_editor as ed, config_plan as plan, config_simulation as sim


class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.root = base / "cfg"
        self.root.mkdir()
        (self.root / "sub").mkdir()
        self.main = self.root / "printer.cfg"
        self.other = self.root / "sub/macros.cfg"
        self.main.write_text("[printer]\n[mcu]\n[stepper_x]\n[stepper_y]\n[stepper_z]\n[include sub/macros.cfg]\n")
        self.other.write_text("[gcode_macro TEST]\ngcode:\n    G90\n")
        self.original = {p: p.read_bytes() for p in (self.main, self.other)}
        for p in [
            patch.object(ed, "DRAFT_DIR", base / "drafts"),
            patch.object(ed.hardware, "moonraker", return_value={"config_file": str(self.main)}),
            patch.object(plan.network_settings, "load_settings", return_value={"model": "x4-plus"}),
            patch.object(plan.hardware, "load_passport", return_value={"model": "x4-plus"})
        ]:
            p.start()
            self.addCleanup(p.stop)
        for name in ("printer.cfg", "sub/macros.cfg"):
            d = ed.get_document(name)
            ed.change_draft({"action": "save", "path": name, "root": d["root"],
                             "revision": None, "base_sha": d["base_sha"], "text": d["text"]+"# changed\n"})
        self.token = plan.report()["token"]

    def test_apply_and_rollback_on_copies(self):
        result = sim.run(self.token)
        self.assertTrue(result["passed"])
        self.assertEqual(result["scenarios"], [
            {"scenario": "apply", "passed": True, "replaced": 2},
            {"scenario": "rollback", "passed": True, "replaced": 1},
            {"scenario": "journal_recovery", "passed": True, "replaced": 1}])
        self.assertFalse(result["live_files_written"])
        self.assertFalse(result["can_apply"])
        for path, data in self.original.items():
            self.assertEqual(path.read_bytes(), data)

    def test_all_writes_are_outside_live_tree(self):
        write = sim._write
        roots = set()
        def checked(root, name, data):
            self.assertNotEqual(root, self.root)
            self.assertNotIn(self.root, root.parents)
            roots.add(root)
            write(root, name, data)
        with patch.object(sim, "_write", side_effect=checked):
            sim.run(self.token)
        self.assertEqual(len(roots), 2)
        self.assertTrue(all(not p.exists() for p in roots))

    def test_stale_plan_blocks(self):
        self.main.write_text("# external\n")
        with self.assertRaises(ed.EditorError):
            sim.run(self.token)

    def test_tampered_payload_blocks(self):
        result, payloads = plan.verify(self.token)
        payloads["printer.cfg"] = b"bad"
        with self.assertRaises(ed.EditorError):
            sim.snapshot(result, payloads)

    def test_unexpected_error_is_not_pass(self):
        with patch.object(sim, "_matches", return_value=False):
            with self.assertRaises(ed.EditorError):
                sim.run(self.token)

    def test_api(self):
        client = app.test_client()
        self.assertEqual(client.post("/api/configuration/simulate", json={"token": self.token},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"}).status_code, 403)
        response = client.post("/api/configuration/simulate", json={"token": self.token},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["passed"])
