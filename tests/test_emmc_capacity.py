import json
from pathlib import Path
import sys
import unittest
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'api'))
from emmc import emmc_capacity as c


class Capacity(unittest.TestCase):
    def setUp(self):
        self.report=dict(status='confirmed',device='mmcblk1',partition='mmcblk1p2',
                         disk_dev='179:0',partition_dev='179:2',physical_bytes=1000000*512,
                         partition_bytes=700000*512,filesystem_bytes=340000000,
                         logical_sector_bytes=512,partitions={
                             'mmcblk1p1':{'start':2048,'size':2048},
                             'mmcblk1p2':{'start':4096,'size':700000},
                             'mmcblk1p3':{'start':800000,'size':100000}})
        self.table={'partitiontable':{'label':'gpt','device':'/dev/mmcblk1','unit':'sectors',
                     'sectorsize':512,'lastlba':999966,'partitions':[
                         {'node':'/dev/'+name,**p,'type':'linux'}
                         for name,p in self.report['partitions'].items()]}}
        self.calls=[]

    def runner(self,name,*args):
        self.calls.append((name,*args))
        if (name,args[0])==('sfdisk','--json'):
            return json.dumps(self.table)
        if (name,args[0])==('sfdisk','--verify'):return ''
        self.fail('unexpected command')

    def check(self):
        return c.verified_tail(self.report,self.runner,lambda *a:None)

    def test_tail_excludes_middle_gaps_and_gpt_metadata(self):
        answer=self.check()
        self.assertEqual(answer['unallocated_bytes'],(999967-900000)*512)
        self.assertEqual(answer['status'],'confirmed')
        self.assertEqual(self.calls,[('sfdisk','--json','/dev/mmcblk1'),
                                    ('sfdisk','--verify','/dev/mmcblk1'),
                                    ('sfdisk','--json','/dev/mmcblk1')])
        self.assertNotIn('can_expand',answer)

    def test_zero_and_dos(self):
        self.table['partitiontable']['lastlba']=899999
        self.assertEqual(self.check()['unallocated_bytes'],0)
        self.table['partitiontable'].pop('lastlba')
        self.table['partitiontable']['label']='dos'
        for part in self.table['partitiontable']['partitions']:part['type']='83'
        self.assertEqual(self.check()['unallocated_bytes'],100000*512)

    def test_mismatch_and_unconfirmed(self):
        self.table['partitiontable']['partitions'][0]['size']-=1
        self.assertIsNone(self.check()['unallocated_bytes'])
        self.report['status']='unconfirmed'
        self.calls.clear()
        self.assertIsNone(self.check()['unallocated_bytes'])
        self.assertEqual(self.calls,[])

    def test_changed_during_check(self):
        def changed(name,*args):
            if args[0]=='--json' and self.calls:self.table['partitiontable']['id']='changed'
            return self.runner(name,*args)
        self.assertIsNone(c.verified_tail(self.report,changed,lambda *a:None)['unallocated_bytes'])

    def test_api_matches_device_and_filesystem(self):
        answer=self.check()
        total=self.report['filesystem_bytes']
        self.assertEqual(c.summary(total,lambda:self.report,lambda:answer)['unallocated_bytes'],answer['unallocated_bytes'])
        for bad in (None,dict(answer,partition='mmcblk1p1'),dict(answer,unallocated_bytes=True),dict(answer,unallocated_bytes=-1)):
            self.assertIsNone(c.summary(total,lambda:self.report,lambda:bad)['unallocated_bytes'])
        self.assertFalse(c.summary(total-1,lambda:self.report,lambda:answer)['backing_device_confirmed'])
        self.assertIsNone(c.summary(total,lambda:self.report,lambda:None)['unallocated_bytes'])


if __name__=='__main__':unittest.main()
