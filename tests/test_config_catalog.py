import unittest
from unittest.mock import patch
from app import app
from modules import config_catalog as c


def pkg(model="x4-pro", name="x4-pro-stock-cfg-1.2.0.zip", version="1.2.0", category="configs"):
    return {"id": 2, "model": model, "name": name, "category": category,
            "version": version, "sha256": "a"*64, "size_bytes": 100,
            "description": "", "url": "https://github.com/Fidorkin/x4-manager/releases/download/v1.0.0/file.zip"}


def record(package):
    return {"key": "b"*64, "model": package["model"], "release": 3,
            "release_version": "0.1.0", "package": package, "size_ok": True}


class CatalogTest(unittest.TestCase):
    def test_explicit_edition_and_independent_version(self):
        r = c.entry(pkg(), "x4-pro", 3, "0.1.0")
        self.assertEqual(r["edition"], "stock")
        self.assertEqual(r["version"], "1.2.0")
        self.assertEqual(r["release_version"], "0.1.0")
        self.assertFalse(r["factory_origin_verified"])
        self.assertFalse(r["payload_verified"])
        self.assertFalse(r["can_install"])

    def test_mismatch_and_legacy_unclassified(self):
        for name in ("X4_Pro_MOD_v1.0.zip", "x4-plus-stock-cfg-1.2.0.zip",
                     "x4-pro-stock-cfg-1.1.0.zip", "x4-pro-stock-macros-1.2.0.zip"):
            self.assertEqual(c.entry(pkg(name=name), "x4-pro", 3, "0.1.0")["edition"],
                             "unclassified")

    def test_groups_both_models(self):
        pro = pkg()
        plus = pkg("x4-plus", "x4-plus-mod-macros-2.0.0.zip", "2.0.0", "macros")
        with patch.object(c.store, "inventory", return_value={"items": [record(pro), record(plus), {"damaged": True}]}):
            r = c.local()
        self.assertEqual(r["damaged"], 1)
        self.assertEqual(r["groups"][0]["editions"][0]["items"][0]["version"], "1.2.0")
        row = r["groups"][1]["editions"][1]["items"][0]
        self.assertEqual(row["version"], "2.0.0")
        self.assertTrue(row["size_ok"])
        self.assertFalse(row["payload_verified"])

    def test_offline_never_calls_api(self):
        with patch.object(c.network_settings, "load_settings", return_value={"online": False, "model": "x4-pro"}), \
             patch.object(c.public_api, "get_updates") as remote:
            with self.assertRaises(c.store.StoreError):
                c.online()
            remote.assert_not_called()

    def test_online_selected_model_and_pagination(self):
        release = {"id": 3, "version": "0.1.0", "packages": [pkg()]}
        with patch.object(c.network_settings, "load_settings", return_value={"online": True, "model": "x4-pro"}), \
             patch.object(c.public_api, "get_updates", return_value={"enabled": True, "items": [release], "before": 3}) as remote:
            r = c.online(4)
            remote.assert_called_once_with("x4-pro", before=4)
        self.assertEqual(r["before"], 3)
        self.assertEqual(r["model"], "x4-pro")

    def test_no_package_download(self):
        with patch.object(c.store, "inventory", return_value={"items": []}), \
             patch.object(c.store, "stage") as stage:
            self.assertEqual(app.test_client().get("/api/packages/catalog").status_code, 200)
            stage.assert_not_called()

    def test_cross_site(self):
        with patch.object(c, "online") as remote:
            r = app.test_client().post("/api/packages/catalog", json={}, headers={
                "X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
            self.assertEqual(r.status_code, 403)
            remote.assert_not_called()

    def test_explicit_metadata_precedes_filename(self):
        for edition in ("mod", "unclassified", "stock"):
            r = c.entry({**pkg(), "edition": edition}, "x4-pro", 3, "0.1.0")
            self.assertEqual(r["edition"], edition)
            self.assertEqual(r["edition_source"], "admin")
            self.assertFalse(r["factory_origin_verified"])

    def test_legacy_or_null_keeps_filename_fallback(self):
        for p in (pkg(), {**pkg(), "edition": None}):
            r = c.entry(p, "x4-pro", 3, "0.1.0")
            self.assertEqual(r["edition"], "stock")
            self.assertEqual(r["edition_source"], "filename")

    def test_invalid_edition(self):
        for p in ({**pkg(), "edition": "invalid"}, {**pkg(), "edition": []},
                  {**pkg(category="firmware"), "edition": "stock"}):
            with self.assertRaises(c.public_api.APIError):
                c.public_api._validate_package(p, "x4-pro")
