import unittest
from modules import model_profiles as p


class ProfileTest(unittest.TestCase):
    def test_reference_dimensions(self):
        for model, expected in (("x4-pro", [240, 240, 260]), ("x4-plus", [300, 300, 400])):
            result = p.assess(model, {})
            self.assertEqual([a["nominal"] for a in result["axes"]], expected)
            self.assertFalse(result["factory_config_verified"])
            self.assertFalse(result["physical_model_detected"])
            self.assertFalse(result["hardware_compatible"])
            self.assertFalse(result["can_apply"])
            self.assertTrue(result["source"].startswith("https://eu.artillery3d.com/"))

    def test_travel_is_not_print_dimension(self):
        result = p.assess("x4-plus", {"x": {"position_min": -6, "position_max": 310},
                                      "y": {"position_min": 0, "position_max": 280},
                                      "z": {"position_min": 0, "position_max": 400}})
        self.assertEqual([a["travel"] for a in result["axes"]], [316, 280, 400])
        self.assertEqual([a["state"] for a in result["axes"]],
                         ["profile_longer", "profile_shorter", "profile_equal"])
        self.assertTrue(all(a["factory_minimum"] is None and a["factory_maximum"] is None
                            for a in result["axes"]))

    def test_unknown_model(self):
        result = p.assess("", {"x": {"position_min": 0, "position_max": 300}})
        self.assertIsNone(result["model"])
        self.assertIsNone(result["axes"][0]["nominal"])
        self.assertEqual(result["axes"][0]["state"], "profile_unknown")

    def test_missing_and_invalid_ranges(self):
        result = p.assess("x4-pro", {"x": {"position_min": 10, "position_max": 5},
                                    "y": {"position_min": False, "position_max": 240},
                                    "z": {"position_min": 0, "position_max": float("inf")}})
        self.assertEqual([a["state"] for a in result["axes"]],
                         ["profile_invalid_range", "profile_unknown", "profile_unknown"])
        self.assertTrue(all(a["travel"] is None for a in result["axes"]))

    def test_attach_does_not_change_identity(self):
        original = {"model": "x4-pro", "snapshot": {"axes": {}}, "status": "identity_changed"}
        result = p.attach(original)
        self.assertEqual(result["status"], "identity_changed")
        self.assertNotIn("profile", original)
        self.assertFalse(result["profile"]["can_apply"])
