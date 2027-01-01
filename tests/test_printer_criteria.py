import unittest
from api.printer_profiles.criteria import checks


class Criteria(unittest.TestCase):
    def test_comparison(self):
        for z,model in ((260,'x4-pro'),(300,'x4-pro'),(300.01,'x4-plus'),(400,'x4-plus')):
            state=checks(dict(board='Makerbase MKS-PI',kinematics='cartesian',klipper_state='ready',z_max=z))
            for key,report in state.items():
                self.assertEqual(report['status'],'match' if key==model else 'mismatch')
                self.assertEqual([r['id'] for r in report['rows']],['board','klipper','kinematics','z_max'])
                self.assertEqual([r['status'] for r in report['rows']],['match']*3+[report['status']])
    def test_unknown_evidence_not_match(self):
        for observed in ({},{'board':'other','kinematics':'corexy','klipper_state':'shutdown','z_max':260},
                         {'board':'Makerbase MKS PI','kinematics':'cartesian','klipper_state':'ready','z_max':700}):
            for report in checks(observed).values():
                self.assertEqual(report['status'],'unknown')
                self.assertNotEqual([r['status'] for r in report['rows']],['match']*4)
