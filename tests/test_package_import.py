import hashlib
import io
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from app import app
from modules import package_import as imp, package_store as store, config_editor as ed


def zipped(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in entries:
            z.writestr(name, value)
    return data.getvalue()


class PackageImportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "cfg"
        self.root.mkdir()
        self.main = self.root / "printer.cfg"
        self.main.write_text("[printer]\n")
        self.key = "a" * 64
        self.payload = self.base / "packages" / self.key / "payload.pkg"
        self.payload.parent.mkdir(parents=True)
        self.patches = [
            patch.object(store, "ROOT", self.base / "packages"),
            patch.object(ed, "DRAFT_DIR", self.base / "drafts"),
            patch.object(ed.hardware, "moonraker", return_value={"config_file": str(self.main)}),
            patch.object(imp.network_settings, "load_settings", return_value={"model": "x4-plus", "online": False})
        ]
        for p in self.patches:
            p.start()
        self.record = patch.object(store, "record")
        self.mock_record = self.record.start()
        self.install_bytes(zipped([("printer.cfg", "[printer]\n# change\n")]))

    def tearDown(self):
        self.record.stop()
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def install_bytes(self, data, name="configs.zip"):
        self.payload.write_bytes(data)
        self.mock_record.return_value = {"model": "x4-plus", "package": {
            "category": "configs", "name": name, "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}}

    def preview(self):
        return imp.change({"action": "preview", "key": self.key,
                           "member": "printer.cfg", "target": "printer.cfg"})

    def test_import_only_draft(self):
        inventory = imp.change({"action": "inspect", "key": self.key})
        self.assertTrue(inventory["members"][0]["matching"])
        plan = self.preview()
        self.assertTrue(plan["can_import"])
        self.assertIn("+# change", plan["diff"])
        result = imp.change({**plan, "action": "import", "confirm": True})
        self.assertTrue(result["imported"])
        self.assertEqual(self.main.read_text(), "[printer]\n")
        self.assertEqual(ed.get_document("printer.cfg")["text"], "[printer]\n# change\n")
        self.assertFalse(self.preview()["can_import"])

    def test_stale_preview(self):
        plan = self.preview()
        self.main.write_text("[printer]\n# external\n")
        with self.assertRaises(store.StoreError):
            imp.change({**plan, "action": "import", "confirm": True})
        self.assertFalse(ed.get_document("printer.cfg")["has_draft"])

    def test_bad_archive_paths(self):
        for name in ("../escape.cfg", "/absolute.cfg", "sub/../bad.cfg", "notes.txt"):
            self.install_bytes(zipped([(name, "bad")]))
            with self.subTest(name=name), self.assertRaises(store.StoreError):
                imp.inventory(self.key)

    def test_symlink_and_limit(self):
        link = zipfile.ZipInfo("link.cfg")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.install_bytes(zipped([(link, "target")]))
        with self.assertRaises(store.StoreError):
            imp.inventory(self.key)
        self.install_bytes(zipped([("big.cfg", b"x" * (ed.MAX_BYTES + 1))]))
        with self.assertRaises(store.StoreError):
            imp.inventory(self.key)

    def test_tampered_package(self):
        self.payload.write_bytes(b"bad")
        with self.assertRaises(store.StoreError):
            imp.inventory(self.key)

    def test_raw_cfg(self):
        self.install_bytes(b"[printer]\n# raw\n", "printer.cfg")
        self.assertTrue(self.preview()["can_import"])

    def test_cross_site(self):
        response = app.test_client().post("/api/packages/import", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
