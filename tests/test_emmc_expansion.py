import json
from pathlib import Path
import sys
import unittest
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'api'))
from emmc.expansion import emmc_expansion as e


class Expansion(unittest.TestCase):
    def setUp(self):
        self.diagnostic={'status':'confirmed','filesystem':'ext4','read_only':False,
                         'expansion_status':'partition_table_check_required',
                         'device':'mmcblk1','partition':'mmcblk1p2','disk_dev':'179:0',
                         'partition_dev':'179:2','physical_bytes':32000000*512,
                         'logical_sector_bytes':512,'partitions':{
                             'mmcblk1p1':{'start':2048,'size':2048},
                             'mmcblk1p2':{'start':4096,'size':10000000}}}
        self.table={'partitiontable':{'label':'gpt','device':'/dev/mmcblk1',
                     'unit':'sectors','sectorsize':512,'lastlba':31999966,
                     'partitions':[{'node':'/dev/'+name,**p,'type':'linux'}
                                   for name,p in self.diagnostic['partitions'].items()]}}
        self.superblock='Block count: 1250000\nBlock size: 4096\n'
        self.dryrun='CHANGE: partition=2 start=4096 old: size=10000000 end=10004096 new: size=31995871 end=31999967\n'
        self.calls=[]
        self.nodes=[]
        self.tools=[]

    def runner(self,name,*args):
        self.calls.append((name,*args))
        if name=='sfdisk' and args[0]=='--json':
            return json.dumps(self.table)
        if name=='sfdisk' and args[0]=='--verify':
            return ''
        if name=='tune2fs' and args[0]=='-l':
            return self.superblock
        if name=='growpart' and args[0]=='--dry-run':
            return self.dryrun
        self.fail('unexpected or destructive command: '+repr((name,args)))

    def plan(self):
        return e.plan(self.diagnostic,self.runner,
                      lambda *args:self.nodes.append(args),lambda name:self.tools.append(name))

    def test_verified(self):
        result=self.plan()
        self.assertEqual(result['plan_status'],'verified_plan')
        self.assertFalse(result['can_expand'])
        self.assertEqual(result['plan']['target_partition_bytes'],31995871*512)
        self.assertEqual(result['plan']['method'],'partition_and_filesystem')
        self.assertEqual(self.nodes,[('/dev/mmcblk1','179:0'),('/dev/mmcblk1p2','179:2')])
        self.assertIn(('growpart','--dry-run','/dev/mmcblk1','2'),self.calls)
        self.assertEqual(self.tools,['resize2fs'])

    def test_factory_x4_reserve_and_missing_growpart(self):
        self.diagnostic['physical_bytes']=15269888*512
        self.diagnostic['partitions']={'mmcblk1p1':{'start':32768,'size':524288},
                                      'mmcblk1p2':{'start':557056,'size':14385152}}
        self.table={'partitiontable':{'label':'dos','device':'/dev/mmcblk1','unit':'sectors',
            'partitions':[{'node':'/dev/'+name,**p,'type':'e' if name.endswith('1') else '83'}
                          for name,p in self.diagnostic['partitions'].items()]}}
        self.superblock='Block count: 1798144\nBlock size: 4096\n'
        original=self.runner
        def runner(name,*args):
            if name=='growpart':raise e.PlanError('missing_growpart')
            return original(name,*args)
        reserve=lambda capacity:capacity-(capacity*98//(100*32768))*32768
        recommended=e.plan(self.diagnostic,runner,lambda *a:None,lambda n:None,
                           mode='recommended',reserve_policy=reserve)
        self.assertEqual(recommended['plan_status'],'nothing_to_expand')
        self.assertEqual(recommended['reserve_bytes'],160*1024**2)
        maximum=e.plan(self.diagnostic,runner,lambda *a:None,lambda n:None,mode='maximum')
        self.assertEqual(maximum['plan_status'],'method_requires_validation')
        self.assertEqual(maximum['planned_growth_bytes'],160*1024**2)
        self.assertFalse(maximum['can_expand'])
        self.assertEqual(maximum['partition_tool'],'sfdisk')
        self.assertEqual(maximum['filesystem_tool'],'resize2fs')

    def test_wrong_boundary(self):
        self.dryrun=self.dryrun.replace('31995871','40000000').replace('31999967','40004096')
        self.assertEqual(self.plan()['plan_status'],'unsafe_growpart_plan')

    def test_mismatch_and_unsupported_sector(self):
        self.table['partitiontable']['partitions'][1]['size']-=1
        self.assertEqual(self.plan()['plan_status'],'partition_table_mismatch')
        self.diagnostic['logical_sector_bytes']=4096
        self.assertEqual(self.plan()['plan_status'],'unsupported_sector_size')

    def test_no_partition_growth_but_filesystem_growth(self):
        self.table['partitiontable']['lastlba']=10004095
        self.superblock='Block count: 1000000\nBlock size: 4096\n'
        result=self.plan()
        self.assertEqual(result['plan_status'],'verified_plan')
        self.assertEqual(result['plan']['method'],'filesystem_only')
        self.assertFalse(any(c[0]=='growpart' for c in self.calls))

    def test_no_space(self):
        self.table['partitiontable']['lastlba']=10004095
        self.assertEqual(self.plan()['plan_status'],'nothing_to_expand')

    def test_filesystem_larger_than_partition(self):
        self.superblock='Block count: 1500000\nBlock size: 4096\n'
        self.assertEqual(self.plan()['plan_status'],'filesystem_larger_than_partition')

    def test_missing_tool(self):
        def missing(*args):
            raise e.PlanError('missing_resize2fs')
        result=e.plan(self.diagnostic,self.runner,lambda *a:None,missing)
        self.assertEqual(result['plan_status'],'missing_resize2fs')
        self.assertFalse(result['can_expand'])

    def test_unconfirmed(self):
        self.diagnostic['status']='unconfirmed'
        self.assertEqual(self.plan()['plan_status'],'unsupported_or_unconfirmed')
        self.assertEqual(self.calls,[])

    def test_extended_table(self):
        self.table['partitiontable']['label']='dos'
        self.table['partitiontable']['partitions'][0]['type']='0f'
        self.assertEqual(self.plan()['plan_status'],'unsupported_extended_partition')

    def test_changed_during_check(self):
        original=self.runner
        def changed(name,*args):
            if name=='sfdisk' and args[0]=='--json' and any(c[0]=='sfdisk' and c[1]=='--json' for c in self.calls):
                self.table['partitiontable']['id']='changed'
            return original(name,*args)
        self.runner=changed
        self.assertEqual(self.plan()['plan_status'],'partition_table_changed')


if __name__=='__main__':unittest.main()
