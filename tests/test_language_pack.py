import unittest
from modules.language_pack import validate_pack, preview_pack

class LanguagePackTest(unittest.TestCase):
    def test_partial(self):
        result = validate_pack(b'{"dashboard":"Sakums"}', "lv", {"dashboard":"Home","save":"Save"})
        self.assertEqual(result["translations"], {"dashboard":"Sakums","save":"Save"})
        self.assertEqual(result["translated"],1)
    def test_invalid(self):
        for raw in [b'{}', b'[]', b'{"unknown":"x"}', b'{"save":1}', b'{"save":"x","save":"y"}', b'{"save":"\\n"}', b'{"save":" "}']:
            with self.assertRaises(ValueError):
                validate_pack(raw,"lv",{"save":"Save"})
        with self.assertRaises(ValueError):
            validate_pack(b'{"save":"x"}',"en",{"save":"Save"})
    def test_real_base(self):
        self.assertGreater(preview_pack(b'{"dashboard":"Start"}',"de")["total"], 500)
