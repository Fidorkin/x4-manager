"""Integration contracts tested with temp workspaces, never real sudo/systemd."""
import io
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import types
import unittest
from unittest.mock import patch
import zipfile

import test_online_update_foundation as fixtures
import test_online_update_activation as activation_fixtures
from installer.printer_safety.check_print_state import PrintBlocked, PrintMonitor
from installer.update import worker
from installer.system import root_bridge
from installer.recovery import activation
from installer.installation import prepare_entry
from installer.state.operation_state import State,exclusive
from installer.downloader.transport import Offline
from installer.build_tools.build_worker import archive
from installer.system.service_control import Service
from installer.build_tools.build_integration import provision_source


def idle_monitor():
    return PrintMonitor(lambda:None)


def blocked_monitor():
    def block():raise PrintBlocked('printer_printing')
    return PrintMonitor(block)


class Worker(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download
    fresh=fixtures.Release.fresh
    installed=activation_fixtures.Activation.installed
    staged=activation_fixtures.Activation.staged
    identities=activation_fixtures.Activation.identities
    # installed() is a fixture method calling fixtures.Release.installed(self).

    def run_worker(self,root,action,**kw):
        options=dict(fetch=lambda online:self.catalog,monitor=idle_monitor,helper_match=lambda catalog:True);options.update(kw)
        return worker.execute(root,action,**options)

    def test_check_during_print_updates_metadata_only(self):
        root=self.installed()
        def forbidden(*a,**kw):self.fail('No installer download or activation during check')
        self.run_worker(root,'check',monitor=blocked_monitor,load=forbidden,invoke=forbidden)
        state=State(root).read()
        self.assertIsNotNone(state['last_check']);self.assertEqual(state['operation']['phase'],'completed')
        self.assertEqual(self.downloads,[])

    def test_offline_verify_uses_cache_without_network(self):
        root=self.installed();self.run_worker(root,'check')
        before=State(root).read()['last_check']
        (root/'installer/.server-mode').write_text('offline')
        (root/'api/start_HTTP_server.py').write_text('corrupt')
        def forbidden(*a,**kw):self.fail('No network during offline verification')
        self.run_worker(root,'verify',fetch=forbidden,monitor=blocked_monitor,load=forbidden)
        state=State(root).read()
        self.assertEqual(state['last_check'],before);self.assertIsNotNone(state['last_verification'])
        self.assertEqual(next(row['state'] for row in state['components'] if row['id']=='x4.api'),'repair')
        with self.assertRaises(Offline):self.run_worker(root,'check',fetch=forbidden)
        self.assertEqual(State(root).read()['operation']['phase'],'blocked')

    def test_update_during_print_never_checks_or_downloads(self):
        root=self.installed()
        def forbidden(*a,**kw):self.fail('No network or application changes')
        with self.assertRaises(PrintBlocked):
            self.run_worker(root,'update',monitor=blocked_monitor,fetch=forbidden,load=forbidden)
        self.assertEqual(State(root).read()['operation']['error'],'printer_printing')

    def test_current_installation_is_not_restarted(self):
        root=self.installed();old=self.identities(root)
        def forbidden(*a,**kw):self.fail('Nothing to update')
        self.run_worker(root,'repair',load=forbidden,invoke=forbidden)
        self.assertEqual(self.identities(root),old)
        self.assertEqual(State(root).read()['operation']['phase'],'up_to_date')

    def test_verified_installer_drives_selective_repair(self):
        root=self.installed();(root/'api/start_HTTP_server.py').write_text('broken')
        service=activation_fixtures.FakeService(root)
        from installer.bootstrap.bootstrap_entry import load_installer
        def load(catalog,inventory,work,online,guard):
            return load_installer(catalog,inventory,work,online,guard,self.download)
        def invoke(args,**kw):
            self.assertEqual(args[1:4],['-I','-B','-c'])
            self.assertTrue((Path(args[5])/'installer/installation/prepare_entry.py').is_file())
            with patch.object(sys,'argv',['-c']+args[6:]),patch.object(prepare_entry,'fetch_package',self.download), \
                 patch.object(prepare_entry,'PrintMonitor',idle_monitor),patch.object(prepare_entry,'Service',lambda guard:service),patch.object(prepare_entry,'matches',return_value=True):
                prepare_entry.main()
        self.run_worker(root,'repair',load=load,invoke=invoke)
        self.assertEqual(self.downloads,['x4.api'])
        self.assertTrue(service.running);self.assertEqual(service.calls,['stop','start'])
        self.assertEqual(State(root).read()['operation']['phase'],'completed')
        self.assertFalse(any((root/'download').iterdir()))

    def test_helper_mismatch_blocks_before_download(self):
        root=self.installed()
        def forbidden(*a,**kw):self.fail('No download or activation when helper differs')
        with self.assertRaisesRegex(ValueError,'helper_upgrade_requires_putty'):
            self.run_worker(root,'update',helper_match=lambda catalog:False,load=forbidden,invoke=forbidden)
        self.assertEqual(self.downloads,[])
        self.assertEqual(State(root).read()['operation']['error'],'helper_upgrade_requires_putty')

    def test_worker_lock_prevents_parallel_operations(self):
        root=self.installed()
        with exclusive(root):
            with self.assertRaises(BlockingIOError):self.run_worker(root,'check')
        self.assertFalse((root/'data/installer/status.json').exists())

    def interrupt(self,root):
        old=self.identities(root);service=activation_fixtures.FakeService(root)
        candidate=self.staged(root);original=activation.transfer
        def interrupted(live,saved):
            original(live,saved);raise SystemExit('power_loss')
        with patch.object(activation,'transfer',interrupted),patch.object(activation,'recover',side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                activation.activate(root,candidate,self.catalog,service,lambda:True,lambda:None)
        return old

    def test_boot_recovery_defers_until_lock_free(self):
        root=self.installed();old=self.interrupt(root)
        with exclusive(root):
            self.assertEqual(worker.prestart(root,idle_monitor),'deferred')
            self.assertNotEqual(self.identities(root),old)
        self.assertEqual(worker.prestart(root,idle_monitor),'recovered')
        self.assertEqual(self.identities(root),old)
        self.assertFalse((root/activation.JOURNAL).exists())
        self.assertEqual(State(root).read()['operation']['phase'],'recovered_files')

    def test_manual_recovery_blocked_while_printing(self):
        root=self.installed();self.interrupt(root);mixed=self.identities(root)
        with self.assertRaises(PrintBlocked):
            self.run_worker(root,'recover',monitor=blocked_monitor)
        self.assertEqual(self.identities(root),mixed)
        with self.assertRaises(PrintBlocked):worker.prestart(root,blocked_monitor)
        self.assertTrue((root/activation.JOURNAL).exists())


class Bridge(unittest.TestCase):
    def setUp(self):
        self.temp=fixtures.tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.u=types.SimpleNamespace(ROOT=self.root,UNIT='x4-manager-home.service',
                                     HELPER='/usr/local/sbin/x4-manager-maintenance')
        self.calls=[]
        self.run=lambda args,**kw:self.calls.append(args)
        self.verify=lambda u,run:None

    def root_action(self,action,guard=lambda:None):
        return root_bridge.root_action(self.u,action,guard,self.run,self.verify)

    def test_fixed_transient_service_runs_as_mks(self):
        self.root_action('online-run-update')
        args=self.calls[0]
        self.assertIn('--unit=x4-manager-online-update.service',args)
        self.assertIn('--uid=mks',args)
        self.assertEqual(args[-5:],['/usr/bin/python3','-I','-B',self.u.HELPER,'online-worker-update'])
        with self.assertRaises(ValueError):self.root_action('online-run-../../anything')

    def test_print_guard_and_rollback_exception(self):
        def blocked():raise PrintBlocked('printer_printing')
        self.root_action('online-run-check',blocked)
        self.root_action('online-run-verify',blocked)
        with self.assertRaises(PrintBlocked):self.root_action('online-run-repair',blocked)
        (self.root/'.x4-switch.json').write_text('{}')
        with self.assertRaises(PrintBlocked):self.root_action('online-run-recover',blocked)
        with self.assertRaises(PrintBlocked):self.root_action('online-service-stop',blocked)
        before=len(self.calls)
        self.root_action('online-rollback-stop',blocked)
        self.assertEqual(self.calls[before:], [['/bin/systemctl','stop',self.u.UNIT]])
        (self.root/'.x4-switch.json').unlink()
        with self.assertRaises(PermissionError):self.root_action('online-rollback-start',blocked)

    def test_changed_unit_rejected(self):
        self.u.SERVICE=Path('/etc/systemd/system/x4-manager-home.service')
        self.u.SUDOERS=Path('/etc/sudoers.d/x4-manager-maintenance')
        self.u.LEDGER=Path('/var/lib/x4-manager-local/changes.json');self.u.verify=lambda:None
        response=types.SimpleNamespace(stdout='FragmentPath='+str(self.u.SERVICE)+'\nDropInPaths=/etc/override.conf\nUser=mks\nNeedDaemonReload=no\nLoadState=loaded\n')
        with patch.object(root_bridge,'trusted'):
            with self.assertRaises(PermissionError):root_bridge.verify_unit(self.u,lambda *a,**kw:response)

    def test_zipapp_is_reproducible_and_contains_recovery(self):
        data=archive();self.assertEqual(data,archive())
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIn('installer/recovery/activation.py',z.namelist())
            self.assertIn('installer/update/worker.py',z.namelist())
            self.assertNotIn('installer/system/root_bridge.py',z.namelist())

    def test_sudo_rules_are_exact_and_old_policy_remains_recognized(self):
        root=Path(__file__).resolve().parents[1]
        source=provision_source((root/'installer/system/provision.py').read_text())
        namespace={'__name__':'provision_test'};exec(compile(source,'provision','exec'),namespace)
        old=namespace['sudo_policy'](self.u,online=False).decode()
        new=namespace['sudo_policy'](self.u,online=True).decode()
        self.assertNotIn('online-',old)
        for action in root_bridge.PERMISSIONS:self.assertIn(self.u.HELPER+' '+action,new)
        self.assertNotIn('*',new);self.assertNotIn('online-worker-',new)


class API(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/'installer/update/http_api.py'
        spec=importlib.util.spec_from_file_location('online_api_test',path)
        cls.api=importlib.util.module_from_spec(spec)
        import installer.printer_safety.check_print_state as ps
        with patch.dict(sys.modules,{'runtime_paths':types.SimpleNamespace(ROOT=Path('/not-in-use')),
                                     'update_recovery.online_print_state':ps}):
            spec.loader.exec_module(cls.api)

    def setUp(self):
        self.tmp=fixtures.tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);(self.root/'installer').mkdir();(self.root/'data').mkdir()
        self.calls=[]

    def call(self,action,body,printer='idle',origin='http://192.168.1.3:8888',allowed=True,busy=False):
        data=json.dumps(body).encode()
        endpoint=types.SimpleNamespace(headers={'Host':'192.168.1.3:8888','Origin':origin,'X-X4-Action':action,'Content-Length':str(len(data))},
            connection=types.SimpleNamespace(getsockname=lambda:('192.168.1.3',8888)),rfile=io.BytesIO(data),_send_json=lambda code,payload:(code,payload))
        def authorized(handler):
            if not allowed:raise PermissionError
        def run(args,**kw):
            self.calls.append(args);return types.SimpleNamespace(returncode=0)
        return self.api.start(endpoint,authorized,root=self.root,printer=lambda:printer,
                              busy=lambda:(busy,None),probe=lambda *a:True,run=run,upgrade_required=lambda root:False)

    def test_check_allowed_when_printing_but_mutation_blocked(self):
        self.assertEqual(self.call('check',{},printer='printing',allowed=False)[0],202)
        self.assertEqual(self.call('update',{'confirm':True},printer='printing')[0],409)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0][-1],'online-run-check')

    def test_offline_read_only_and_access_control(self):
        (self.root/'installer/.server-mode').write_text('offline')
        self.assertEqual(self.call('check',{})[0],409)
        self.assertEqual(self.call('verify',{})[0],202)
        self.assertEqual(self.call('repair',{'confirm':True},allowed=False)[0],403)
        self.assertEqual(self.call('verify',{},origin='https://other.invalid')[0],403)
        self.assertEqual(self.call('repair',{'confirm':1})[0],400)
        self.assertEqual(self.call('verify',{},busy=True)[0],409)
        self.assertEqual(len(self.calls),1)

    def test_status_is_local_and_tracks_interruption(self):
        state=State(self.root);state.update('update','switching')
        value=self.api.status(self.root,probe=lambda:True,busy=lambda:(False,'exit-code'),printer=lambda:'paused')
        self.assertEqual(value['operation']['phase'],'interrupted')
        self.assertFalse(value['can_apply']);self.assertTrue(value['can_check'])
        self.assertEqual(self.api.logs(self.root)[0]['operation'],'update')


class Health(unittest.TestCase):
    def test_controller_fixed_actions_and_print_guard(self):
        calls=[]
        service=Service(lambda:None,run=lambda args,**kw:calls.append(args))
        service.control('stop');service.control('rollback-start')
        self.assertEqual(calls[0][-1],'online-service-stop')
        self.assertEqual(calls[1][-1],'online-rollback-start')
        with self.assertRaises(ValueError):service.control('restart-klipper')

    def test_health_checks_all_versions_and_assets(self):
        info={'installer_version':'0.47.0-dev','core_version':'0.23.0-dev','api_version':'0.30.0-dev'}
        payload={'manager_id':'x4-manager','installer_version':info['installer_version'],
                 'version':info['core_version'],'api_version':info['api_version']}
        documents={'/api/system':json.dumps(payload).encode(),'/':b'id="app-shell"',
                   '/app.js':b'X4PublishedLayout','/app.css':b'.card'}
        requests=[]
        class Connection:
            def __init__(self,*args,**kwargs):pass
            def request(self,method,path):requests.append(path);self.path=path
            def getresponse(self):return types.SimpleNamespace(status=200,read=lambda limit:documents[self.path])
            def close(self):pass
        service=Service(run=lambda *a,**kw:types.SimpleNamespace(returncode=0),connection=Connection,
                        addresses=lambda:['192.168.1.3'],sleep=lambda x:None)
        service.verify(Path('/unused'),info)
        self.assertEqual(requests,list(documents))
        payload['api_version']='0.0.0';documents['/api/system']=json.dumps(payload).encode()
        with self.assertRaisesRegex(RuntimeError,'manager_health_check_failed'):service.verify(Path('/unused'),info)
