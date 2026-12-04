import json
import unittest
from pathlib import Path
from html.parser import HTMLParser
from app import app, VERSION
from scripts.check_manager import PAGES

ROOT = Path(__file__).resolve().parents[1]


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.keys, self.scripts = [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs: self.ids.append(attrs["id"])
        if "data-i18n" in attrs: self.keys.append(attrs["data-i18n"])
        if tag == "script" and "src" in attrs: self.scripts.append(attrs["src"])


class ReleaseReadiness(unittest.TestCase):
    def test_all_pages_render_and_locales(self):
        ru = json.loads((ROOT / "static/locales/ru.json").read_text())
        en = json.loads((ROOT / "static/locales/en.json").read_text())
        self.assertEqual(set(ru), set(en))
        with app.test_client() as client:
            for path in PAGES:
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200)
                    html = response.get_data(as_text=True)
                    self.assertIn("Version " + VERSION, html)
                    page = Page()
                    page.feed(html)
                    self.assertEqual(len(page.ids), len(set(page.ids)))
                    self.assertTrue(set(page.keys).issubset(ru), set(page.keys)-set(ru))
                    for src in page.scripts:
                        self.assertTrue(src.startswith("/static/"))
                        self.assertTrue((ROOT / src.lstrip("/").split("?")[0]).is_file())

    def test_read_only_route_methods(self):
        expected = {"/api/versions": {"GET","POST"},
                    "/api/packages/catalog": {"GET","POST"},
                    "/api/packages/status": {"POST"},
                    "/api/configuration/loaded": {"GET"},
                    "/api/maintenance": {"GET"}}
        rules = {rule.rule:rule.methods - {"HEAD","OPTIONS"} for rule in app.url_map.iter_rules()}
        for path, methods in expected.items():
            self.assertEqual(rules[path],methods)

    def test_public_demo_has_all_pages(self):
        # The real build and browser test run as separate CI steps.
        source = (ROOT / "demo/build.mjs").read_text()
        for path in PAGES:
            self.assertIn('["'+(path.lstrip("/") or "index")+'",',source)
