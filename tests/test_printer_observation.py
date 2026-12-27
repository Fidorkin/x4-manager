import json
from pathlib import Path
import tempfile
import unittest
from api.printer_status.observations import serial_observation, fluidd_observation
from installer.verification.helper_identity import digest, matches, catalog_matches


class Observations(unittest.TestCase):
    def test_config_loaded_by_klipper(self):
        serial='/dev/serial/by-id/usb-klipper'
        def fetch(host,port,path,max_bytes):
            self.assertEqual((host,port),('127.0.0.1',7125))
            self.assertIn('configfile=settings',path)
            return json.dumps({'result':{'status':{'configfile':{'settings':{'mcu':{'serial':serial}}},'webhooks':{'state':'ready'}}}}).encode()
        self.assertEqual(serial_observation(fetch),{'serial':serial,'state':'ready'})

    def test_unavailable_serial_and_wrong_http_server(self):
        self.assertIsNone(serial_observation(lambda *a:None)['serial'])
        self.assertEqual(fluidd_observation('192.168.31.11',lambda *a:b'<title>Mainsail</title>')['state'],'unknown')
        self.assertEqual(fluidd_observation('192.168.31.11',lambda *a:b'<title>Fluidd</title>')['address'],'http://192.168.31.11/')
        self.assertIsNone(fluidd_observation('8.8.8.8',lambda *a: self.fail('External host'))['address'])

    def test_helper_identity_requires_protected_exact_bytes(self):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name);helper=path/'helper';candidate=path/'cleanup.py'
            helper.write_bytes(b'old');candidate.write_bytes(b'new')
            self.assertFalse(matches(candidate,helper))
            self.assertFalse(catalog_matches({'components':[{'id':'x4.uninstaller','files':{'cleanup.py':digest(candidate)}}]},helper))
            self.assertIsNotNone(digest(candidate))
            helper.unlink();helper.symlink_to(candidate)
            self.assertIsNone(digest(helper,True))
