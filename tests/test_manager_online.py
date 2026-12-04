import unittest
from unittest.mock import patch
from app import app

HEADERS = {"X-X4-Request": "local", "Sec-Fetch-Site": "same-origin"}


class ManagerOnlineTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    @patch("app.public_api.get_updates")
    @patch("app.network_settings.load_settings", return_value={"online": False, "model": "x4-pro"})
    def test_offline_blocks_network(self, settings, remote):
        response = self.client.post("/api/online/updates", json={}, headers=HEADERS)
        self.assertEqual(response.status_code, 403)
        remote.assert_not_called()

    @patch("app.public_api.get_updates")
    @patch("app.network_settings.load_settings", return_value={"online": True, "model": "x4-plus"})
    def test_model_selected_server_side(self, settings, remote):
        remote.return_value = {"enabled": False, "items": [], "before": None}
        response = self.client.post("/api/online/updates", json={"model": "x4-pro"}, headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        remote.assert_called_once_with("x4-plus", before=None)

    @patch("app.network_settings.save_settings")
    def test_cross_site_write_blocked(self, save):
        response = self.client.post("/api/settings", json={"online": True, "model": "x4-pro"},
                                    headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        save.assert_not_called()

    def test_pages_render_without_auth(self):
        for path in ("/", "/diagnostics", "/settings", "/updates", "/shops", "/announcements"):
            self.assertEqual(self.client.get(path).status_code, 200, path)


    @patch("app.public_api.get_health")
    @patch("app.network_settings.update_settings", return_value={"online": True, "model": "x4-plus"})
    def test_mode_switch_never_contacts_remote(self, save, remote):
        payload = {"action": "mode", "online": True, "expected": False, "confirm": True}
        response = self.client.post("/api/settings", json=payload, headers=HEADERS)
        self.assertEqual(response.status_code, 200)
        save.assert_called_once_with(payload)
        remote.assert_not_called()

    @patch("app.network_settings.update_settings")
    def test_mode_cross_site_blocked(self, update):
        response = self.client.post("/api/settings", json={"action": "mode", "online": True},
                                    headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        update.assert_not_called()
