import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import language_pack

class LanguageRoutesTest(unittest.TestCase):
    def test_import(self):
        with tempfile.TemporaryDirectory() as root, patch.object(language_pack,"PACK_DIR",Path(root)):
            c=app.test_client()
            url="/api/languages/de"
            headers={"X-X4-Request":"local","X-X4-Confirm":"import"}
            self.assertEqual(c.get(url).status_code,404)
            self.assertEqual(c.post(url,json={"dashboard":"Start"}).status_code,403)
            self.assertEqual(c.post(url,json={"dashboard":"Start"},headers={"X-X4-Request":"local"}).status_code,400)
            self.assertEqual(c.post(url,json={"dashboard":"Start"},headers={**headers,"Sec-Fetch-Site":"cross-site"}).status_code,403)
            self.assertEqual(c.post(url,json={"dashboard":"Start"},headers=headers).status_code,200)
            self.assertEqual(c.get(url).json["translations"]["dashboard"],"Start")
            self.assertEqual(c.get("/api/languages").json["items"][0]["language"],"de")
            self.assertEqual(c.post(url,data='{"dashboard":"a","dashboard":"b"}',content_type="application/json",headers=headers).status_code,400)
            self.assertEqual(c.get(url).json["translations"]["dashboard"],"Start")
