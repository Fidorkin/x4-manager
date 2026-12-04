import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import package_status as s, package_store as store, public_api

PKG = {"id": 2, "model": "x4-pro", "name": "cfg.zip", "category": "configs",
       "version": "1.0.0", "sha256": "a"*64, "size_bytes": 100,
       "description": "", "url": "https://github.com/Fidorkin/x4-manager/releases/download/v1/cfg.zip"}
KEY = store.key_for("x4-pro", 3, PKG)
RECORD = {"model": "x4-pro", "release": 3, "release_version": "0.1.0", "package": PKG, "key": KEY}


class StatusTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for p in (patch.object(store, "ROOT", Path(temp.name)),
                  patch.object(store, "record", return_value=RECORD),
                  patch.object(s.network_settings, "load_settings", return_value={"model":"x4-pro","online":True})):
            p.start()
            self.addCleanup(p.stop)
        (store.ROOT / KEY).mkdir()

    def test_explicit_and_sticky_revoked(self):
        with patch.object(public_api, "get_package_status", return_value={"status":"revoked"}):
            self.assertTrue(s.check(KEY)["revoked"])
        with patch.object(public_api, "get_package_status", side_effect=public_api.APIError("offline")):
            for _ in range(13):
                s.check(KEY)
        result = s.report(KEY)
        self.assertTrue(result["revoked"])
        self.assertEqual(len(result["history"]), 12)
        self.assertEqual(result["last"]["status"], "error")
        self.assertEqual(s.import_blocker(KEY, RECORD), "package_revoked")

    def test_unavailable_not_revoked(self):
        with patch.object(public_api, "get_package_status", return_value={"status":"unavailable"}):
            r = s.check(KEY)
        self.assertFalse(r["revoked"])
        self.assertFalse(r["can_install"])
        self.assertIsNone(s.import_blocker(KEY, RECORD))

    def test_listed_metadata_match(self):
        response = {"status":"listed","release_version":"0.1.0","package":PKG}
        with patch.object(public_api, "get_package_status", return_value=response):
            self.assertEqual(s.check(KEY)["last"]["status"], "listed")
        with patch.object(public_api, "get_package_status", return_value={**response,"package":{**PKG,"version":"2.0.0"}}):
            self.assertEqual(s.check(KEY)["last"]["status"], "mismatch")

    def test_offline_never_calls(self):
        s.network_settings.load_settings.return_value={"model":"x4-pro","online":False}
        with patch.object(public_api,"get_package_status") as remote:
            with self.assertRaises(store.StoreError):s.check(KEY)
            remote.assert_not_called()

    def test_corrupt_history(self):
        (store.ROOT / KEY / "status.json").write_text("bad")
        with self.assertRaises(store.StoreError):s.import_blocker(KEY,RECORD)

    def test_api_cross_site(self):
        with patch.object(s,"check") as check:
            r=app.test_client().post("/api/packages/status",json={"key":KEY},
                headers={"X-X4-Request":"local","Sec-Fetch-Site":"cross-site"})
            self.assertEqual(r.status_code,403)
            check.assert_not_called()

    def test_status_client(self):
        params=s.identity(RECORD)
        with patch.object(public_api,"_get_json",return_value={**params,"status":"revoked"}):
            self.assertEqual(public_api.get_package_status(**params)["status"],"revoked")
        with patch.object(public_api,"_get_json",return_value={**params,"release":4,"status":"revoked"}):
            with self.assertRaises(public_api.APIError):public_api.get_package_status(**params)
