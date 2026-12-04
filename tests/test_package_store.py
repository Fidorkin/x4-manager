import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import package_store as store

PAYLOAD = b"test package"
PKG = {"id": 2, "model": "x4-plus", "name": "macros.zip", "category": "macros",
       "version": "1.0.0", "sha256": hashlib.sha256(PAYLOAD).hexdigest(),
       "size_bytes": len(PAYLOAD), "description": "",
       "url": "https://github.com/Fidorkin/x4-manager/releases/download/v1.0.0/macros.zip"}
RELEASE = {"id": 3, "version": "1.0.0", "packages": [PKG]}
REQUEST = {"action": "stage", "release": 3, "package_id": 2, "model": "x4-plus",
           "sha256": PKG["sha256"]}


class Response(io.BytesIO):
    status = 200
    headers = {"Content-Length": str(len(PAYLOAD))}


class PackageStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "packages"
        self.patches = [
            patch.object(store, "ROOT", self.root),
            patch.object(store, "RESERVE", 0),
            patch.object(store.network_settings, "load_settings", return_value={"online": True, "model": "x4-plus"}),
            patch.object(store.public_api, "get_updates", return_value={"enabled": True, "items": [RELEASE]}),
            patch.object(store, "open_download", side_effect=lambda pkg: Response(PAYLOAD)),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_stage_verify_delete(self):
        data = store.stage(REQUEST)
        self.assertTrue(data["verified"])
        self.assertEqual((self.root / data["key"] / "payload.pkg").read_bytes(), PAYLOAD)
        self.assertEqual(len(store.inventory()["items"]), 1)
        self.assertTrue(store.change({"action": "verify", "key": data["key"]})["verified"])
        store.change({"action": "delete", "key": data["key"]})
        self.assertFalse(store.inventory()["items"])

    def test_download_report_only_new_verified_and_consented(self):
        with patch.object(store.feedback, "report_download", return_value=True) as report:
            result = store.stage({**REQUEST, "download_consent": True})
            self.assertTrue(result["download_reported"])
            report.assert_called_once()
            store.stage({**REQUEST, "download_consent": True})
            report.assert_called_once()

    def test_download_without_consent(self):
        with patch.object(store.feedback, "report_download") as report:
            store.stage(REQUEST)
            report.assert_not_called()

    def test_offline(self):
        store.network_settings.load_settings.return_value = {"online": False, "model": "x4-plus"}
        with self.assertRaises(store.StoreError):
            store.stage(REQUEST)
        store.public_api.get_updates.assert_not_called()

    def test_revoked(self):
        store.public_api.get_updates.return_value = {"enabled": True, "items": []}
        with self.assertRaises(store.StoreError):
            store.stage(REQUEST)
        store.open_download.assert_not_called()

    def test_changed_hash(self):
        with self.assertRaises(store.StoreError):
            store.stage({**REQUEST, "sha256": "0"*64})
        store.open_download.assert_not_called()

    def test_wrong_bytes_cleanup(self):
        store.open_download.side_effect = lambda pkg: Response(b"x"*len(PAYLOAD))
        with self.assertRaises(store.StoreError):
            store.stage(REQUEST)
        self.assertFalse(store.inventory()["items"])
        self.assertFalse(list(self.root.glob(".incoming-*")))

    def test_tampering(self):
        data = store.stage(REQUEST)
        (self.root / data["key"] / "payload.pkg").write_bytes(b"x"*len(PAYLOAD))
        with self.assertRaises(store.StoreError):
            store.change({"action": "verify", "key": data["key"]})

    def test_quota(self):
        with patch.object(store, "MAX_TOTAL", 1), self.assertRaises(store.StoreError):
            store.stage(REQUEST)
        store.open_download.assert_not_called()

    def test_no_traversal(self):
        with self.assertRaises(store.StoreError):
            store.change({"action": "delete", "key": "../config"})
