import os
import unittest
from unittest.mock import patch
from app import app, contribute_url

class ContributeLinkTest(unittest.TestCase):
    def test_unconfigured(self):
        with patch.dict(os.environ, {"X4_CONTRIBUTE_URL":""}):
            self.assertEqual(contribute_url(),"")
            self.assertEqual(app.test_client().get("/contribute").status_code,200)
    def test_configured(self):
        with patch.dict(os.environ, {"X4_CONTRIBUTE_URL":"https://example.test"}):
            self.assertEqual(contribute_url(),"https://example.test/")
            self.assertIn(b'href="https://example.test/"',app.test_client().get("/contribute").data)
    def test_invalid(self):
        for url in ["javascript:alert(1)","http://example.test","https://user@example.test","https://example.test/?x=1"]:
            with patch.dict(os.environ, {"X4_CONTRIBUTE_URL":url}):
                self.assertEqual(contribute_url(),"")
