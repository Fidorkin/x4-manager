import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import feedback as f, network_settings as n

HEADERS={"X-X4-Request":"local","Sec-Fetch-Site":"same-origin"}


class ModeConsentTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        for obj,name,value in ((f,"ROOT",root),(n,"SETTINGS_FILE",root/"network.json")):
            p=patch.object(obj,name,value)
            p.start()
            self.addCleanup(p.stop)
        n.save_settings({"model":"x4-plus","online":False})
        p=patch.object(f,"post")
        self.remote=p.start()
        self.addCleanup(p.stop)

    def choose(self, enabled=False, expected=False, **extra):
        data={"action":"online_mode","confirm":True,"expected_online":False,
              "enabled":enabled,"expected_enabled":expected,"consent":enabled}
        return app.test_client().post("/api/feedback",headers=HEADERS,json={**data,**extra})

    def test_default_no_id(self):
        r=self.choose()
        self.assertEqual(r.status_code,200)
        self.assertEqual(n.load_settings(),{"model":"x4-plus","online":True})
        self.assertFalse(r.json["feedback"]["enabled"])
        self.assertIsNone(f.load()["installation_id"])
        self.remote.assert_not_called()

    def test_remember_and_withdraw(self):
        self.assertEqual(self.choose(True).status_code,200)
        old=f.load()["installation_id"]
        self.assertTrue(old)
        n.update_settings({"action":"mode","online":False,"expected":True,"confirm":True})
        self.assertTrue(f.public_state()["enabled"])
        self.assertEqual(self.choose(False,True).status_code,200)
        self.assertFalse(f.public_state()["enabled"])
        self.assertEqual(f.load()["installation_id"],old)
        self.remote.assert_not_called()

    def test_stale_and_missing_consent(self):
        self.assertEqual(self.choose(True,True).status_code,409)
        self.assertEqual(self.choose(True,False,consent=False).status_code,400)
        self.assertEqual(self.choose(False,False,confirm=False).status_code,400)
        self.assertFalse(n.load_settings()["online"])
        self.assertFalse(f.public_state()["enabled"])
        self.remote.assert_not_called()

    def test_mode_write_failure_is_explicit(self):
        with patch.object(n,"_write_settings",side_effect=OSError("test")):
            r=self.choose(True)
        self.assertEqual(r.status_code,500)
        self.assertEqual(r.json["error"],"mode_consent_partial")
        self.assertFalse(n.load_settings()["online"])
        self.assertTrue(f.public_state()["enabled"])
        self.remote.assert_not_called()

    def test_cross_site(self):
        r=app.test_client().post("/api/feedback",json={"action":"online_mode"},headers={
            "X-X4-Request":"local","Sec-Fetch-Site":"cross-site"})
        self.assertEqual(r.status_code,403)
        self.assertFalse(n.load_settings()["online"])
        self.remote.assert_not_called()
