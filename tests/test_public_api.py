import unittest
from unittest.mock import patch

from modules import public_api as api


def package(**changes):
    item = {
        "id": 1, "model": "x4-pro", "name": "macros.zip",
        "category": "macros", "version": "1.0.0",
        "url": "https://github.com/Fidorkin/x4-manager/releases/download/v1.0.0/macros.zip",
        "sha256": "a" * 64, "size_bytes": 100, "description": ""
    }
    item.update(changes)
    return item


def manifest(**changes):
    release = {"id": 1, "schema": 1, "version": "1.0.0",
               "notes": "", "packages": [package()]}
    release.update(changes)
    return {"enabled": True, "items": [release], "before": None}


class PublicAPITest(unittest.TestCase):
    @patch.object(api, "_get_json")
    def test_disabled(self, fetch):
        fetch.return_value = {"enabled": False, "items": [], "before": None}
        self.assertFalse(api.get_updates("x4-pro")["enabled"])

    @patch.object(api, "_get_json")
    def test_valid(self, fetch):
        fetch.return_value = manifest()
        self.assertEqual(api.get_updates("x4-pro")["items"][0]["version"], "1.0.0")
        fetch.assert_called_once_with("/v1/updates", {"model": "x4-pro"})

    @patch.object(api, "_get_json")
    def test_invalid_packages(self, fetch):
        for changed in (
            {"model": "x4-plus"}, {"sha256": "not-a-hash"},
            {"size_bytes": -1}, {"size_bytes": True},
            {"name": "../firmware.bin"}, {"category": []},
            {"url": "https://example.com/file"},
            {"url": "https://github.com/Fidorkin/x4-manager/releases/latest/download/a"}
        ):
            with self.subTest(changed=changed):
                fetch.return_value = manifest(packages=[package(**changed)])
                with self.assertRaises(api.APIError):
                    api.get_updates("x4-pro")

    @patch.object(api, "_get_json")
    def test_invalid_model_no_network(self, fetch):
        with self.assertRaises(api.APIError):
            api.get_updates("../x4-pro")
        fetch.assert_not_called()

    @patch.object(api, "_get_json")
    def test_pagination(self, fetch):
        fetch.return_value = manifest()
        api.get_updates("x4-pro", before=42)
        fetch.assert_called_once_with("/v1/updates", {"model": "x4-pro", "before": 42})


if __name__ == "__main__":
    unittest.main()
