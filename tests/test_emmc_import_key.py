import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'scripts'))
from import_emmc_public_key import install_public


class ImportKey(unittest.TestCase):
    def test_public_only_import(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            trust=folder/'trust.py'
            trust.write_bytes((BASE/'api/emmc/policy/emmc_trust.py').read_bytes())
            key=subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048'],
                               stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True).stdout
            pem=subprocess.run(['openssl','pkey','-pubout'],input=key,stdout=subprocess.PIPE,check=True).stdout
            der=subprocess.run(['openssl','pkey','-pubin','-outform','DER'],input=pem,stdout=subprocess.PIPE,check=True).stdout
            fingerprint=hashlib.sha256(der).hexdigest()
            key_id='x4-emmc-cloud-'+fingerprint[:24]
            manifest=folder/'public.json'
            manifest.write_text(json.dumps(dict(schema=1,key_id=key_id,public_key_pem=pem.decode(),sha256=fingerprint)))
            self.assertEqual(install_public(manifest,trust),key_id)
            source=trust.read_text()
            self.assertNotIn('PRIVATE KEY',source)
            self.assertIn(key_id,source)
            self.assertIn('x4-emmc-baseline-',source)
            with self.assertRaises(ValueError):
                install_public(manifest,trust)


if __name__=='__main__':unittest.main()
