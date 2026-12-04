import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import version_inventory as v, config_editor as ed, package_store as store

PKG = {"name":"x4-manager-0.10.0.zip","category":"other","version":"0.10.0"}
KEY = "a"*64
RECORD = {"model":"x4-pro","package":{"name":"cfg.zip","version":"1.0.0","category":"configs"},
          "bundle":{"manifest_verified":True}}
FILES = {"printer.cfg":"[printer]\n","macros.cfg":"# macro\n"}


class VersionTests(unittest.TestCase):
    def test_numeric_manager_comparison(self):
        self.assertEqual(v.manager_candidate(PKG,"0.9.0"),"version_newer")
        self.assertEqual(v.manager_candidate(PKG,"0.11.0"),"version_older")
        self.assertEqual(v.manager_candidate(PKG,"0.10.0"),"version_same")
        self.assertEqual(v.manager_candidate({**PKG,"version":"9.0.0"},"0.9.0"),"version_unknown")
        self.assertEqual(v.manager_candidate({**PKG,"category":"firmware"},"0.9.0"),"version_unknown")
        self.assertEqual(v.relation("1.0.0-rc1","1.0.0"),"version_unknown")

    def test_annotation_nonmutating(self):
        page={"enabled":True,"items":[{"packages":[PKG]}],"before":None}
        self.assertEqual(v.annotate(page,"0.9.0")["items"][0]["packages"][0]["version_comparison"],"version_newer")
        self.assertNotIn("version_comparison",PKG)

    def test_disk_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for path,text in FILES.items():(root/path).write_text(text)
            with patch.object(store,"ROOT",root/"packages"), \
                 patch.object(v.package_import,"read_package",return_value=(RECORD,FILES)), \
                 patch.object(v.package_status,"load",return_value={"revoked":False,"history":[]}), \
                 patch.object(ed,"config_root",return_value=(root,"printer.cfg")), \
                 patch.object(v.network_settings,"load_settings",return_value={"model":"x4-pro"}):
                result=v.compare(KEY)
                self.assertEqual(result["outcome"],"version_content_match")
                self.assertFalse(result["installed_version_verified"])
                self.assertFalse(result["loaded_config_verified"])
                self.assertFalse(result["can_install"])
                (root/"macros.cfg").write_text("different")
                self.assertEqual(v.compare(KEY)["outcome"],"version_content_diff")
                (root/"macros.cfg").unlink()
                self.assertEqual(v.compare(KEY)["outcome"],"version_content_unknown")

    def test_changed_observation(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(store,"ROOT",Path(temp)), \
             patch.object(v.package_import,"read_package",return_value=(RECORD,{"printer.cfg":"a"})), \
             patch.object(v.package_status,"load",return_value={"revoked":True,"history":[]}), \
             patch.object(ed,"config_root",return_value=(Path(temp),"printer.cfg")), \
             patch.object(ed,"read_config",side_effect=[("a",ed.digest(b"a")),("b",ed.digest(b"b"))]), \
             patch.object(v.network_settings,"load_settings",return_value={"model":"x4-pro"}):
            result=v.compare(KEY)
            self.assertEqual(result["outcome"],"version_observation_changed")
            self.assertTrue(result["revoked"])

    def test_unknown_versions_not_inferred(self):
        with patch.object(store,"inventory",return_value={"items":[]}), \
             patch.object(v.network_settings,"load_settings",return_value={"model":"x4-pro"}):
            r=v.local("0.33.0")
        self.assertEqual(r["manager_version"],"0.33.0")
        for key in ("configuration_version","macros_version","firmware_package_version","display_package_version"):
            self.assertIsNone(r[key])

    def test_cross_site(self):
        with patch.object(v,"compare") as compare:
            r=app.test_client().post("/api/versions",json={"key":KEY},
                headers={"X-X4-Request":"local","Sec-Fetch-Site":"cross-site"})
            self.assertEqual(r.status_code,403)
            compare.assert_not_called()
