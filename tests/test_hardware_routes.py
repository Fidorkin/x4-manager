import unittest
from unittest.mock import patch
from app import app


class HardwareRoutesTest(unittest.TestCase):
    def test_page(self):
        self.assertEqual(app.test_client().get("/hardware").status_code, 200)

    @patch("app.hardware.confirm")
    def test_cross_site_confirmation_blocked(self, confirm):
        response = app.test_client().post("/api/hardware",
            json={"confirm": True, "token": "test"},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        confirm.assert_not_called()
