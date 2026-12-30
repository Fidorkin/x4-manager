"""Read-only evidence checks; never query a real printer or system path in tests."""
import json
from pathlib import Path
import tempfile
import unittest
from api.printer_profiles import detection as d


class Evidence(unittest.TestCase):
    def observed(self,**changes):
        return dict({'board':'Makerbase mks-pi','kinematics':'cartesian',
                     'klipper_state':'ready','z_max':260},**changes)

    def test_threshold_preserved_only_with_supporting_evidence(self):
        for z,expected in [(260,'x4-pro'),(300,'x4-pro'),(300.01,'x4-plus'),(400,'x4-plus')]:
            with self.subTest(z=z):self.assertEqual(d.x4_model(self.observed(z_max=z)),expected)
        for changes,reason in [({'board':None},'board_unknown'),({'board':'Other Makerbase board'},'board_unknown'),
                               ({'board':'Fake Makerbase mks-pi'},'board_unknown'),({'klipper_state':'shutdown'},'klipper_unavailable'),
                               ({'kinematics':'corexy'},'kinematics_unknown'),({'z_max':None},'z_unknown'),
                               ({'z_max':10},'z_unknown'),({'z_max':700},'z_unknown'),({'z_max':True},'z_unknown'),
                               ({'z_max':float('nan')},'z_unknown'),({'z_max':10**500},'z_unknown')]:
            with self.subTest(changes=changes):
                self.assertEqual(d.evidence_status(self.observed(**changes)),reason)
                self.assertIsNone(d.x4_model(self.observed(**changes)))

    def test_board_read_is_bounded_and_exact(self):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'model'
            for raw,expected in [(b'Makerbase MKS-PI\0','Makerbase MKS-PI'),(b'\xff',None),
                                  (b'Makerbase\0MKS-PI',None),(b'a'*257,None)]:
                path.write_bytes(raw);self.assertEqual(d.read_board(path),expected)
            path.unlink();self.assertIsNone(d.read_board(path))

    def test_only_one_local_read_of_loaded_configuration(self):
        expected={'result':{'status':{'configfile':{'settings':{'printer':{'kinematics':'cartesian'},'stepper_z':{'position_max':400}}},'webhooks':{'state':'ready'}}}}
        calls=[]
        class Response:
            status=200
            def read(self,limit):
                calls.append(('read',limit));return json.dumps(expected).encode()
        class Connection:
            def request(self,method,path,headers):calls.append((method,path))
            def getresponse(self):return Response()
            def close(self):calls.append(('close',))
        def connection(host,port,timeout):
            self.assertEqual((host,port,timeout),('127.0.0.1',7125,2));return Connection()
        result=d.observation(connection,lambda:'Makerbase mks-pi')
        self.assertEqual(d.x4_model(result),'x4-plus')
        self.assertEqual(calls,[('GET','/printer/objects/query?configfile=settings&webhooks'),('read',d.MAX_RESPONSE+1),('close',)])

    def test_unreachable_or_incomplete_is_unknown(self):
        def fail(*args,**kwargs):raise OSError('unreachable')
        self.assertIsNone(d.x4_model(d.observation(fail,lambda:'Makerbase mks-pi')))


if __name__=='__main__':unittest.main()
