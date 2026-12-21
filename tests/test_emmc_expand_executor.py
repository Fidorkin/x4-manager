import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'api'))
from emmc.expansion import emmc_expand_executor as x
from emmc.expansion import emmc_expansion as e
import test_emmc_expansion as fixture_module


class Executor(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture_module.Expansion()
        self.fixture.setUp()
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.writes=[]
        self.dump='label: gpt\nunit: sectors\n/dev/mmcblk1p1 : start=2048, size=2048, type=linux\n/dev/mmcblk1p2 : start=4096, size=10000000, type=linux\n'
        self.fixture.dryrun+='\n# === old sfdisk -d ===\n'+self.dump+'# === new sfdisk -d ===\n'+self.dump.replace('size=10000000','size=31995871')
        self.original=self.fixture.plan()['plan']
        self.request={'confirm':True,'backup_confirmed':True,'plan_id':self.original['plan_id']}
        self.idle_count=0

    def idle(self):
        self.idle_count+=1

    def read(self,name,*args):
        if name=='sfdisk' and args[0]=='--dump':
            return self.dump
        return self.fixture.runner(name,*args)

    def write(self,name,*args):
        self.writes.append((name,*args))
        # Never invoke a real disk tool. Assert backup was persisted first.
        folder=next(self.root.iterdir())
        self.assertTrue((folder/'table.sfdisk').is_file())
        if name=='growpart':
            self.fixture.table['partitiontable']['partitions'][1]['size']=31995871
            self.fixture.diagnostic['partitions']['mmcblk1p2']['size']=31995871
        elif name=='resize2fs':
            self.fixture.superblock='Block count: 3999483\nBlock size: 4096\n'
        else:
            self.fail('unexpected write '+name)

    def run_plan(self,writer=None,journal_factory=None):
        return x.execute(self.request,self.idle,planner=self.fixture.plan,
                         diagnose=lambda:self.fixture.diagnostic,reader=self.read,
                         writer=writer or self.write,check_device=lambda *a:None,
                         journal_factory=journal_factory or (lambda *a:x.Journal(*a,state=self.root,owner=os.getuid())))

    def test_expands_in_order(self):
        result=self.run_plan()
        self.assertEqual(result['status'],'complete')
        self.assertEqual(self.writes,[('growpart','/dev/mmcblk1','2'),('resize2fs','/dev/mmcblk1p2')])
        self.assertTrue((Path(result['backup'])/'complete.json').exists())
        self.assertEqual((Path(result['backup'])/'table.sfdisk').read_text(),self.dump)

    def test_confirmation_and_stale_plan(self):
        self.request['backup_confirmed']=False
        with self.assertRaises(e.PlanError):self.run_plan()
        self.request['backup_confirmed']=True
        self.request['plan_id']='0'*64
        with self.assertRaises(e.PlanError):self.run_plan()
        self.assertEqual(self.writes,[])

    def test_backup_failure(self):
        def fail(*a):
            raise OSError('disk full')
        with self.assertRaises(OSError):self.run_plan(journal_factory=fail)
        self.assertEqual(self.writes,[])

    def test_no_resize_if_kernel_stale(self):
        def write(name,*args):
            self.writes.append((name,*args))
            self.fixture.table['partitiontable']['partitions'][1]['size']=31995871
            # Kernel view intentionally still old.
        result=self.run_plan(writer=write)
        self.assertEqual(result['status'],'needs_recheck')
        self.assertEqual(len(self.writes),1)
        self.assertTrue((Path(result['backup'])/'needs_recheck.json').exists())

    def test_no_resize_when_other_partition_changes(self):
        def write(name,*args):
            self.write(name,*args)
            self.fixture.table['partitiontable']['partitions'][0]['type']='changed'
        self.assertEqual(self.run_plan(writer=write)['status'],'needs_recheck')
        self.assertEqual(len(self.writes),1)

    def test_unexpected_proposed_table(self):
        self.fixture.dryrun=self.fixture.dryrun.replace('size=31995871, type=linux','size=31995871, type=changed')
        with self.assertRaisesRegex(e.PlanError,'unsafe_growpart_dump'):
            self.run_plan()
        self.assertEqual(self.writes,[])

    def test_partial_resize_failure(self):
        def write(name,*args):
            if name=='resize2fs':
                self.writes.append((name,*args))
                raise e.PlanError('write_failed_resize2fs')
            self.write(name,*args)
        result=self.run_plan(writer=write)
        self.assertEqual(result['status'],'needs_recheck')
        self.assertTrue((Path(result['backup'])/'filesystem_started.json').exists())
        # Fresh check recognizes already-expanded partition.
        self.assertEqual(self.fixture.plan()['plan']['method'],'filesystem_only')
        self.assertEqual(len(self.writes),2)


if __name__=='__main__':unittest.main()
