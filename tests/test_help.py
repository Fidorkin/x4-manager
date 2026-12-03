import json
import re
import unittest
from pathlib import Path
from app import app

ROOT = Path(__file__).resolve().parent.parent

class HelpTest(unittest.TestCase):
    def test_page(self):
        r = app.test_client().get("/help")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn('href="/help"', html)
        self.assertIn('id="help-contents"', html)
        self.assertIn('aria-current="page" data-i18n="help"', html)

    def test_translations(self):
        html = (ROOT / "templates/help.html").read_text(encoding="utf-8")
        keys = set(re.findall(r'data-i18n="([^"]+)"', html))
        for lang in ("ru", "en"):
            locale = json.loads((ROOT / "static/locales" / (lang + ".json")).read_text(encoding="utf-8"))
            for key in keys:
                self.assertTrue(locale.get(key), (lang, key))

    def test_anchors_and_routes(self):
        html = (ROOT / "templates/help.html").read_text(encoding="utf-8")
        ids = re.findall(r'id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        for anchor in re.findall(r'href="#([^"]+)"', html):
            self.assertIn(anchor, ids)
        client = app.test_client()
        for route in re.findall(r'href="(/[a-z]+)"', html):
            self.assertEqual(client.get(route).status_code, 200, route)
