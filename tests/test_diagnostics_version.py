import unittest
from unittest.mock import patch
from app import app, VERSION, DIAGNOSTIC_SECTIONS


class DiagnosticsVersionTest(unittest.TestCase):
    def test_version_comes_from_app(self):
        with patch.dict(DIAGNOSTIC_SECTIONS, {"software": lambda: {"fluidd": {}}}):
            response = app.test_client().get("/api/diagnostics/software")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["manager_version"], VERSION)
