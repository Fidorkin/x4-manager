"""No printer, network, services, or active installation are touched by these tests."""
import copy
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from installer.printer_safety.check_print_state import classify, print_state, PrintBlocked, PrintMonitor
from installer.verification import manifest as m
from installer.downloader.transport import fetch_catalog, fetch_package, Offline
from installer.build_tools.release_builder import build_release
from installer.verification.local_inventory import Inventory, plan
from installer.installation.candidate import assemble
from installer.package import package


def ready():
    return {'webhooks':{'state':'ready'},'print_stats':{'state':'standby'},
            'pause_resume':{'is_paused':False},'idle_timeout':{'state':'Idle'},
            'virtual_sdcard':{'is_active':False}}


class Guard(unittest.TestCase):
    def test_strict_states(self):
        self.assertEqual(classify(ready()),'idle')
        for object_,field,value,expected in (
                ('print_stats','state','printing','printing'),('print_stats','state','paused','paused'),
                ('print_stats','state','error','unknown'),('virtual_sdcard','is_active',True,'printing'),
                ('virtual_sdcard','is_active',0,'unknown'),('pause_resume','is_paused',True,'paused'),
                ('idle_timeout','state','Printing','busy'),('webhooks','state','shutdown','unknown')):
            status=ready();status[object_][field]=value
            self.assertEqual(classify(status),expected)
        for key in ready():
            status=ready();del status[key]
            self.assertEqual(classify(status),'unknown')
        self.assertEqual(classify(None),'unknown')

    def test_network_failure_unknown(self):
        def fail(*args,**kwargs):raise OSError('unreachable')
        self.assertEqual(print_state(fail),'unknown')

    def test_monitor_rate_and_force(self):
        now=[0];calls=[]
        monitor=PrintMonitor(lambda:calls.append(now[0]),clock=lambda:now[0])
        monitor();monitor();self.assertEqual(calls,[0]);monitor(force=True)
        now[0]=1;monitor();self.assertEqual(calls,[0,0,1])


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.base=Path(cls.tmp.name)
        cls.dist=cls.base/'dist';package(cls.dist,include_online_engine=True)
        cls.release=cls.base/'release';cls.catalog=build_release(cls.dist,cls.release)
        cls.rows=m.validate(cls.catalog)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def setUp(self):
        self.work=tempfile.TemporaryDirectory(dir=str(self.base));self.addCleanup(self.work.cleanup)
        self.work=Path(self.work.name)
        # Capture name and path for every package request; no external network.
        self.downloads=[]

    def download(self,row,dest,online,guard):
        guard();self.assertTrue(online());self.downloads.append(row['id'])
        shutil.copyfile(str(self.release/'packages'/m.artifact_name(row['id'],row['version'],row['sha256'])),str(dest))
        return dest

    def fresh(self,guard=lambda:None):
        candidate=self.work/'candidate'
        tasks=assemble(self.catalog,Inventory(self.work/'uninstalled'),candidate,lambda:True,guard,self.download)
        self.assertTrue(all(x['state']=='missing' for x in tasks));self.assertEqual(len(self.downloads),len(self.rows))
        self.assertEqual(self.downloads[0],'x4.installer')
        return candidate

    def installed(self):
        candidate=self.fresh();root=self.work/'installed';root.mkdir()
        app=root/'app';candidate.rename(app)
        for name in ('api','adapter','printer_data','installer','uninstaller'):
            (app/name).rename(root/name)
        (app/'.split_runtime').write_text('printer_data\nservices\nstate\nstorage\ndownload\n')
        (root/'download').mkdir();self.downloads.clear();return root

    def test_partition_covers_verified_kit(self):
        self.assertEqual(len(self.rows),29)
        self.assertTrue({'x4.core','x4.api','x4.installer','x4.adapter'}<=set(self.rows))
        candidate=self.fresh()
        with zipfile.ZipFile(next(self.dist.glob('x4.manager-*.zip'))) as kit:
            for name in kit.namelist():
                if not name.endswith('/'):
                    self.assertEqual((candidate/name).read_bytes(),kit.read(name),name)
        self.assertEqual(set(x['id'] for x in self.catalog['components']),set(self.downloads))

    def test_cached_installer_is_not_reported_as_another_download(self):
        reports=[]
        assemble(self.catalog,Inventory(self.work/'uninstalled'),self.work/'candidate',
                 lambda:True,lambda:None,self.download,lambda *args:reports.append(args),
                 cached_ids={'x4.installer'})
        self.assertEqual([r for r in reports if 'x4.installer' in r],
                         [('reuse','x4.installer')])
        self.assertIn('x4.installer',self.downloads)
        self.assertTrue((self.work/'candidate/installer/installer.json').is_file())

    def test_exact_components_reused(self):
        root=self.installed();inv=Inventory(root)
        self.assertTrue(all(x['state']=='current' for x in plan(self.catalog,inv)))
        assemble(self.catalog,inv,self.work/'candidate2',lambda:True,lambda:None,self.download)
        self.assertEqual(self.downloads,[])

    def test_missing_and_corrupt_components_only(self):
        root=self.installed();shutil.rmtree(root/'app/core/modules/system/klipper')
        (root/'api/start_HTTP_server.py').write_text('damaged')
        inv=Inventory(root);rows={x['id']:x for x in plan(self.catalog,inv)}
        self.assertEqual(rows['x4.extension.klipper']['state'],'missing');self.assertEqual(rows['x4.api']['state'],'repair')
        assemble(self.catalog,inv,self.work/'candidate2',lambda:True,lambda:None,self.download)
        self.assertEqual(set(self.downloads),{'x4.extension.klipper','x4.api'})
        self.assertEqual((root/'api/start_HTTP_server.py').read_text(),'damaged')
        self.assertFalse((root/'app/core/modules/system/klipper').exists())

    def test_moved_component_preserved_in_inventory(self):
        root=self.installed();source=root/'app/core/modules/system/klipper';target=root/'app/core/modules/equipment/My_Klipper'
        source.rename(target)
        inv=Inventory(root)
        self.assertEqual(inv.paths['x4.extension.klipper'],target)
        self.assertTrue(all(x['state']=='current' for x in plan(self.catalog,inv)))
        self.assertFalse(source.exists())

    def test_no_downgrade(self):
        root=self.installed();p=root/'app/core/modules/system/klipper/extension.json'
        data=json.loads(p.read_bytes());data['version']='9.0.0';p.write_text(json.dumps(data))
        inv=Inventory(root);rows={x['id']:x for x in plan(self.catalog,inv)}
        self.assertEqual(rows['x4.extension.klipper']['state'],'newer')
        with self.assertRaisesRegex(ValueError,'newer_component_present'):
            assemble(self.catalog,inv,self.work/'candidate2',lambda:True,lambda:None,self.download)
        self.assertEqual(self.downloads,[])

    def test_print_start_discards_candidate(self):
        calls=[0]
        def guard():
            if self.downloads:raise PrintBlocked('printer_printing')
            calls[0]+=1
        with self.assertRaises(PrintBlocked):
            assemble(self.catalog,Inventory(self.work/'new'),self.work/'candidate',lambda:True,guard,self.download)
        self.assertFalse((self.work/'candidate').exists())
        self.assertEqual(list(self.work.iterdir()),[])

    def test_offline_never_downloads(self):
        with self.assertRaises(Offline):
            assemble(self.catalog,Inventory(self.work/'new'),self.work/'candidate',lambda:False,lambda:None,self.download)
        self.assertEqual(self.downloads,[])

    def test_checksums_and_paths_rejected(self):
        for change in (lambda row:row['files'].update({'../escape':'a'*64}),
                       lambda row:row.update(sha256='x'*64),
                       lambda row:row.update(requires={'x4.core':'9.0.0'}),
                       lambda row:row.update(root='../../outside')):
            data=copy.deepcopy(self.catalog);change(data['components'][0])
            with self.assertRaises(ValueError):m.validate(data)
        with self.assertRaisesRegex(ValueError,'duplicate_catalog_key'):
            m.parse(b'{"schema":1,"schema":1}')
        self.assertGreater(m.version_key('0.10.0-dev'),m.version_key('0.9.9'))

    def test_download_verification_and_cleanup(self):
        row=self.rows['x4.core'];target=self.work/'package.zip'
        def wrong(url,stream,limit,online,guard):
            stream.write(b'x');return 1,m.digest(b'x')
        with self.assertRaisesRegex(ValueError,'checksum'):
            fetch_package(row,target,lambda:True,lambda:None,wrong)
        self.assertEqual(list(self.work.iterdir()),[])
        def cancelled(url,stream,limit,online,guard):
            stream.write(b'x');raise PrintBlocked('printing')
        with self.assertRaises(PrintBlocked):fetch_package(row,target,lambda:True,lambda:None,cancelled)
        self.assertEqual(list(self.work.iterdir()),[])
        def valid(url,stream,limit,online,guard):
            raw=(self.release/'packages'/m.artifact_name(row['id'],row['version'],row['sha256'])).read_bytes()
            stream.write(raw);return len(raw),m.digest(raw)
        self.assertEqual(fetch_package(row,target,lambda:True,lambda:None,valid),target)

    def test_metadata_check_can_run_while_printing(self):
        calls=[]
        def metadata(url,stream,limit,online,**kwargs):
            self.assertTrue(online());calls.append(url);stream.write((self.release/'current.json').read_bytes())
        self.assertEqual(fetch_catalog(lambda:True,metadata),self.catalog)
        self.assertEqual(len(calls),1)

    def test_bootstrap_reuses_current_installer_and_downloads_only_it_if_damaged(self):
        from installer.bootstrap.bootstrap_entry import load_installer
        root=self.installed();work=self.work/'boot';work.mkdir()
        selected,seed=load_installer(self.catalog,Inventory(root),work,lambda:True,lambda:None,self.download)
        self.assertIsNone(seed);self.assertEqual(self.downloads,[])
        self.assertTrue((selected/'installer/installation/prepare_entry.py').is_file())
        (root/'installer/installation/prepare_entry.py').unlink()
        other=self.work/'boot2';other.mkdir()
        selected,seed=load_installer(self.catalog,Inventory(root),other,lambda:True,lambda:None,self.download)
        self.assertEqual(self.downloads,['x4.installer']);self.assertTrue(seed.is_file())
        self.assertTrue((selected/'installer/installation/prepare_entry.py').is_file())

    def test_real_stream_is_killed_when_print_starts(self):
        import subprocess,time
        from installer.downloader.transport import transfer, BASE_URL
        started=time.monotonic();called=[];process=[]
        def spawn(*args,**kwargs):
            child=subprocess.Popen([sys.executable,'-u','-c','import sys,time; sys.stdout.buffer.write(b"chunk"); sys.stdout.flush(); time.sleep(20)'],**kwargs)
            process.append(child);return child
        def guard():
            called.append(1)
            if len(called)>1:raise PrintBlocked('printer_printing')
        with self.assertRaises(PrintBlocked):
            transfer(BASE_URL+'packages/example.zip',io.BytesIO(),1024,lambda:True,guard,popen=spawn)
        self.assertLess(time.monotonic()-started,4)
        self.assertIsNotNone(process[0].poll())

    def test_status_survives_new_instance_and_lock_excludes_second_worker(self):
        from installer.state.operation_state import State,exclusive
        root=self.installed();(root/'app/data').rename(root/'data');(root/'app/temp').rename(root/'temp')
        with exclusive(root):
            with self.assertRaises(BlockingIOError):
                with exclusive(root):pass
            state=State(root);report=plan(self.catalog,Inventory(root));state.checked(report,self.catalog['release'])
            state.update('prepare','download','x4.installer',1,2)
        saved=State(root).read();self.assertEqual(saved['components'],report)
        self.assertEqual(saved['operation']['component'],'x4.installer')
        self.assertIsNotNone(saved['last_check'])

    def test_offline_flag_and_missing_updater_fail_closed(self):
        from installer.bootstrap.bootstrap_entry import server_online
        root=self.installed();flag=root/'installer/.server-mode'
        self.assertTrue(server_online(root));flag.write_text('offline');self.assertFalse(server_online(root))
        flag.unlink();shutil.rmtree(root/'installer');self.assertFalse(server_online(root))


if __name__=='__main__':unittest.main()
