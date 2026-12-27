"""PuTTY bootstrap, verified provisioning, retention and rendered card contracts."""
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
import test_online_update_activation as af
import test_online_update_worker as wf
from installer.printer_safety.check_print_state import PrintBlocked
from installer.bootstrap import bootstrap_entry as boot
from installer.installation import initial_install
from installer.installation import prepare_entry
from installer.backup import backup_rotation
from installer.build_tools.build_bootstrap import build,launcher
from installer.recovery.fs_ops import identity
from installer.verification.local_inventory import Inventory
from installer.state.operation_state import State

class Bootstrap(unittest.TestCase):
    setUpClass=classmethod(fixtures.Release.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.Release.tearDownClass.__func__)
    setUp=fixtures.Release.setUp
    download=fixtures.Release.download
    fresh=fixtures.Release.fresh
    installed=af.Activation.installed
    staged=af.Activation.staged

    def execute(self,root,action,**kw):
        options=dict(fetch=lambda online:self.catalog,monitor=wf.idle_monitor,probe=lambda:False)
        options.update(kw)
        return boot.execute(root,action,**options)

    def test_existing_worker_does_not_replace_putty_provisioning(self):
        root=self.installed();calls=[]
        def forbidden(*a,**kw):self.fail('PuTTY must not delegate privileged upgrade to an old worker')
        def invoke(args,**kw):calls.append(args[-1])
        def load(catalog,inventory,work,online,guard):
            return boot.load_installer(catalog,inventory,work,online,guard,self.download)
        self.execute(root,'install',probe=lambda:True,launch=forbidden,load=load,invoke=invoke)
        self.assertEqual(calls,['install'])
        self.assertFalse(any((root/'download').iterdir()))

    def test_print_guard_before_bootstrap_downloads(self):
        def forbidden(*a,**kw):self.fail('No download during printing')
        with self.assertRaises(PrintBlocked):
            self.execute(self.work/'uninstalled','install',monitor=wf.blocked_monitor,fetch=forbidden)
        self.assertFalse((self.work/'uninstalled').exists())

    def test_fresh_bootstrap_selects_installer_first_and_cleans_candidate(self):
        root=self.work/'uninstalled';calls=[]
        def load(catalog,inventory,work,online,guard):
            return boot.load_installer(catalog,inventory,work,online,guard,self.download)
        def invoke(args,**kw):
            self.assertEqual(args[-1],'install')
            self.assertTrue((Path(args[5])/'installer/installation/initial_install.py').is_file())
            with patch.object(sys,'argv',['-c']+args[6:]),patch.object(prepare_entry,'fetch_package',self.download), \
                 patch.object(prepare_entry,'PrintMonitor',wf.idle_monitor):
                def provision(candidate,root,catalog,inventory,guard):
                    self.assertFalse(inventory.exists)
                    initial_install.provision(candidate,root,catalog,inventory,guard,
                        run=lambda *a:calls.append(a[-1]),auth=lambda:calls.append('auth'))
                    # Simulate the installed split tree without root, systemd or UFW.
                    root.mkdir(exist_ok=True)
                    shutil.copytree(candidate,root/'app')
                    app=root/'app'
                    for name in ('api','adapter','printer_data','installer','uninstaller','data','logs','trash'):(app/name).rename(root/name)
                    (app/'temp').rmdir()
                    (root/'backups').mkdir();(app/'backups').rename(root/'backups/components')
                    (root/'download').mkdir(exist_ok=True);(app/'.server-mode').unlink()
                    (app/'.split_runtime').write_text(initial_install.MARKER)
                with patch.object(prepare_entry,'provision',provision):
                    prepare_entry.main()
        self.execute(root,'install',load=load,invoke=invoke)
        self.assertEqual(calls,['check','auth','install'])
        self.assertEqual(self.downloads[0],'x4.installer')
        self.assertEqual(len(self.downloads),len(self.rows));self.assertEqual(len(set(self.downloads)),len(self.rows))
        self.assertTrue((root/'data/installer/catalog.json').exists())
        self.assertEqual(State(root).read()['operation']['phase'],'completed')
        self.assertEqual(list(self.work.iterdir()),[root])

    def test_legacy_provisioner_verification_precedes_elevation(self):
        root=self.installed();candidate=self.staged(root);calls=[]
        run=lambda *a:calls.append(a[-1])
        auth=lambda:calls.append('auth')
        initial_install.provision(candidate,root,self.catalog,Inventory(root),lambda:None,run,auth)
        self.assertEqual(calls,['auth','upgrade-helper'])
        calls.clear();(candidate/'core/extra.py').write_text('extra')
        with self.assertRaises(ValueError):
            initial_install.provision(candidate,root,self.catalog,Inventory(root),lambda:None,run,auth)
        self.assertEqual(calls,[])

    def test_sudo_without_authorization_fails_without_prompt(self):
        calls=[]
        def run(args,**kw):calls.append(args);return types.SimpleNamespace(returncode=1)
        with self.assertRaisesRegex(PermissionError,'sudo_authorization_unavailable'):
            initial_install.authorize(run,lambda:False,lambda:False)
        self.assertEqual(calls,[['/usr/bin/sudo','-n','-v']])

    def test_factory_authorization_rejection_prevents_install(self):
        root=self.work/'fresh';candidate=self.fresh();calls=[]
        def deny():
            raise PermissionError('sudo_authorization_unavailable')
        with self.assertRaisesRegex(PermissionError,'sudo_authorization_unavailable'):
            initial_install.provision(candidate,root,self.catalog,Inventory(root),lambda:None,
                                      run=lambda *a:calls.append(a[-1]),auth=deny)
        self.assertEqual(calls,['check'])
        self.assertFalse(root.exists())

    def test_print_start_while_waiting_for_authorization_blocks_install(self):
        root=self.work/'fresh';candidate=self.fresh();calls=[];printing=[False]
        def guard():
            if printing[0]:raise PrintBlocked('printer_busy')
        def auth():
            calls.append('auth');printing[0]=True
        with self.assertRaises(PrintBlocked):
            initial_install.provision(candidate,root,self.catalog,Inventory(root),guard,
                                      run=lambda *a:calls.append(a[-1]),auth=auth)
        self.assertEqual(calls,['check','auth'])
        self.assertFalse(root.exists())

    def test_launcher_is_reproducible_and_shell_valid(self):
        one=self.work/'one.pyz';two=self.work/'two.pyz';script=self.work/'install.sh';other=self.work/'other.sh'
        build(one);build(two);self.assertEqual(one.read_bytes(),two.read_bytes())
        launcher(one,script);launcher(two,other);self.assertEqual(script.read_bytes(),other.read_bytes())
        subprocess.run(['/bin/bash','-n',str(script)],check=True)
        self.assertNotIn('curl',script.read_text())
        self.assertIn('sha256sum --quiet -c -',script.read_text())

    def test_rotation_keeps_unique_user_files(self):
        home=self.work/'snapshots';home.mkdir()
        def snapshot(n,content):
            path=home/('online-backup.'+n*32);(path/'app').mkdir(parents=True)
            (path/'app/file').write_text(content)
            (path/'receipt.json').write_text(json.dumps({'operation':'online-update-v1','previous':identity(path/'app')}))
            return path
        newest=snapshot('a','personal');duplicate=snapshot('b','personal');different=snapshot('c','unique')
        self.assertEqual(backup_rotation.rotate(newest,lambda:True,lambda:None),[duplicate.name])
        self.assertTrue(newest.exists());self.assertTrue(different.exists());self.assertFalse(duplicate.exists())

    def test_card_renderer_uses_own_folder_and_header_button(self):
        candidate=self.fresh()
        script="""import sys
from pathlib import Path
app=Path(sys.argv[1]);sys.path[:0]=[str(app/x) for x in ('core','api','installer/update','installer')]
from card_management import manager_cards as m
page=m.web_asset(app/'core/web/index.html')
assert b'data-order-id="settings-update-recovery"' in page.split(b'data-view="settings"')[1]
assert b'data-update-check' in page
js=m.web_asset(app/'core/web/app.js')
assert b'/api/installer/' in js and b'"lastCheck"' in js
assert b'.update-recovery-body' in m.web_asset(app/'core/web/app.css')
assert m.installed_state(app/'manager-cards.json')['items']['settings-update-recovery']['local_only'] is True
Path(sys.argv[2]).write_bytes(js)
"""
        rendered=self.work/'rendered.js'
        subprocess.run([sys.executable,'-I','-B','-c',script,str(candidate),str(rendered)],check=True)
        subprocess.run(['node','--check',str(rendered)],check=True)

    def test_explicit_backup_removal_recognizes_online_snapshots_only(self):
        from installer.build_tools.build_integration import removal_source
        source=(Path(__file__).resolve().parents[1]/'uninstaller/remove_runtime.py').read_text()
        ns={'__name__':'remove_test'}
        exec(compile(removal_source(source),'uninstaller','exec'),ns)
        root=self.work/'fixture';online=root/'backups/online';online.mkdir(parents=True)
        for name in ('online-backup.'+'a'*32,'.redundant-online-backup.'+'b'*32,'personal'):
            (online/name).mkdir()
        ns['snapshot_backups'](root)
        self.assertEqual([x.name for x in online.iterdir()],['personal'])
