import unittest
import json
from pathlib import Path
TABLE = json.loads((Path(__file__).with_name("fixtures")/"printer_detection.json").read_text())
from api.printer_profiles.criteria import checks


class Criteria(unittest.TestCase):
    def test_comparison(self):
        for z,model in ((260,'x4-pro'),(300,'x4-pro'),(300.01,'x4-plus'),(400,'x4-plus')):
            state=checks(dict(board='Makerbase MKS-PI',kinematics='cartesian',klipper_state='ready',z_max=z),TABLE)
            self.assertEqual(state['m1-pro'],{'rows':[],'status':'unknown'})
            for key,report in state.items():
                if key=='m1-pro':continue
                self.assertEqual(report['status'],'match' if key==model else 'mismatch')
                self.assertEqual([r['id'] for r in report['rows']],['board','klipper','kinematics','architecture','z_max'])
                self.assertEqual([r['status'] for r in report['rows']],['match']*3+['unknown',report['status']])
    def test_unknown_evidence_not_match(self):
        for observed in ({},{'board':'other','kinematics':'corexy','klipper_state':'shutdown','z_max':260},
                         {'board':'Makerbase MKS PI','kinematics':'cartesian','klipper_state':'ready','z_max':700}):
            for report in checks(observed,TABLE).values():
                self.assertEqual(report['status'],'unknown')
                self.assertNotEqual([r['status'] for r in report['rows']],['match']*4)
