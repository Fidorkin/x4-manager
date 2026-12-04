import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import language_pack as packs

class LanguageStoreTest(unittest.TestCase):
    def test_import_and_replace(self):
        with tempfile.TemporaryDirectory() as root, patch.object(packs,"PACK_DIR",Path(root)):
            self.assertEqual(packs.installed_languages(),[])
            packs.import_pack(b'{"dashboard":"Start"}',"de")
            self.assertEqual(packs.load_pack("de")["translations"]["dashboard"],"Start")
            with self.assertRaises(ValueError):
                packs.import_pack(b'{"__nonexistent_test_key__":"bad"}',"de")
            self.assertEqual(packs.load_pack("de")["translations"]["dashboard"],"Start")
            packs.import_pack(b'{"dashboard":"Startseite"}',"de")
            self.assertEqual(packs.installed_languages()[0]["translated"],1)
            self.assertEqual(packs.load_pack("de")["translations"]["dashboard"],"Startseite")
            (Path(root)/"de.json").write_text("bad")
            self.assertEqual(packs.installed_languages(),[])
            with self.assertRaises(ValueError):
                packs.load_pack("../en")
