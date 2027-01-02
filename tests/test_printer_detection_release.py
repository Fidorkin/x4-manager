import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from api.printer_profiles.criteria import checks
from api.printer_profiles.rule_table import read, UID
from installer.build_tools.publish_printer_detection import publish
from installer.verification import manifest as m

ROOT = Path(__file__).resolve().parents[1]


class PrinterDetectionRelease(unittest.TestCase):
    def test_edit_required_and_additional(self):
        table = json.loads((ROOT/'tests/fixtures/printer_detection.json').read_text())
        observed = dict(board='Makerbase MKS PI',klipper_state='ready',kinematics='cartesian',z_max=260,architecture='other')
        # Additional mismatches don't block identification; changing to required does.
        for rule in table['models']['x4-pro']:
            if rule['id']=='architecture':
                rule['mode']='additional'
        self.assertEqual(checks(observed,table)['x4-pro']['status'],'match')
        for rule in table['models']['x4-pro']:
            if rule['id']=='architecture':
                rule['mode']='required'
        self.assertEqual(checks(observed,table)['x4-pro']['status'],'mismatch')
        observed['board']='unknown board'
        self.assertEqual(checks(observed,table)['x4-pro']['status'],'unknown')

    def test_table_only_publication(self):
        initial=m.parse((ROOT/'releases/current_v2.json').read_bytes())
        prior=m.validate(initial).get(UID)
        if prior is None:
            self.skipTest('first component release not yet built')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            shutil.copytree(ROOT/'printer_detection',root/'printer_detection')
            release=root/'releases';release.mkdir()
            (release/'packages').mkdir();(release/'history').mkdir()
            (release/'current_v2.json').write_bytes((ROOT/'releases/current_v2.json').read_bytes())
            table=read(root/'printer_detection')
            # Works for any published subset, including an empty model.
            previous=table['models']['x4-pro']
            new_rules=[{'id':'x_max','mode':'additional','value':{'min':0,'max':500,'exclusive_min':False}}]
            table['models']['x4-pro']=[] if previous==new_rules else new_rules
            version=publish(root,table,prior['version'])
            new=m.parse((release/'current_v2.json').read_bytes())
            after=m.validate(new)
            self.assertEqual(version,after[UID]['version'])
            self.assertGreater(m.version_key(new['release']),m.version_key(initial['release']))
            self.assertEqual([r for r in new['components'] if r['id']!=UID],[r for r in initial['components'] if r['id']!=UID])
            self.assertEqual(len(list((release/'packages').glob('*.zip'))),1)
            with self.assertRaises(ValueError):publish(root,table,prior['version'])
