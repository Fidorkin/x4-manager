import unittest
from unittest.mock import patch
from app import app


class ConfigRouteTest(unittest.TestCase):
    def test_page(self):
        self.assertEqual(app.test_client().get("/configuration").status_code, 200)

    @patch("app.config_editor.change_draft")
    def test_cross_site_write_blocked(self, change):
        result = app.test_client().post("/api/configuration", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(result.status_code, 403)
        change.assert_not_called()

    @patch("app.config_editor.list_configs", return_value={"items": []})
    def test_list_route(self, items):
        self.assertEqual(app.test_client().get("/api/configuration").json, {"items": []})
