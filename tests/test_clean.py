import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer import clean
from installer.system import provision
from installer.build import build,registry as p
from uninstaller import cleanup as u


class Clean(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.root=self.base/'x4-manager'
        self.kit=self.base/'kit'
        build(self.kit)
        embedded=runpy.run_path(str(self.kit/'installer/system/provision.py'))
        self.commands=[]
        sysroot=self.base/'fake-system'
        sysroot.mkdir()
        state=sysroot/'ledger'
        self.fs=dict(ROOT=self.root,SERVICE=sysroot/'manager.service',SUDOERS=sysroot/'sudoers',
                     HELPER=str(sysroot/'helper'),RULE=state/'ufw.json',LEDGER=state/'changes.json')
        for mock in (patch.multiple(u,**self.fs),patch.object(u,'idle'),patch.object(clean.c,'idle'),
                     patch.object(u,'run',side_effect=self.command),patch.object(u.shutil,'which',return_value=None),
                     patch.multiple(provision,SERVICE_TEXT=embedded['SERVICE_TEXT'],HELPER_TEXT=embedded['HELPER_TEXT']),
                     patch.object(clean.stage,'SOURCE',self.kit)):
            mock.start()
            self.addCleanup(mock.stop)
        self.assertEqual(provision.HELPER_TEXT,(self.kit/'uninstaller/cleanup.py').read_text())

    def command(self,*args,**kwargs):
        self.commands.append(args)
        return SimpleNamespace(stdout='not-found\n' if args[:2]==('systemctl','show') else '')

    def invoke(self,core=False):
        def simulate(verb,*args):
            if verb=='check':
                return provision.check_system(u)
            provision.install_system(u,*args)
        with patch.object(clean,'privileged',side_effect=simulate):
            clean.install(self.root,self.kit,'192.168.1.23','192.168.1.2',core)

    def test_clean_and_remove(self):
        with patch.object(provision,'service_ready'):
            self.invoke()
        u.verify()
        self.assertEqual(len(p.scan(self.root/'app')[1]),18)
        self.assertEqual(p.read(self.root/'uninstaller/.uninstall-client')['address'],'192.168.1.2')
        self.assertTrue(p.server_online(self.root/'app'))
        self.assertFalse((self.root/'installer/.server-mode').exists())
        self.assertFalse((self.root/'app/.uninstall-client').exists())
        self.assertFalse((self.root/'app/.server-mode').exists())
        self.assertIn(('systemctl','enable','--now',u.UNIT),self.commands)
        self.assertTrue((self.root/'api/start_HTTP_server.py').is_file())
        self.assertFalse((self.root/'app/api/start_HTTP_server.py').exists())
        self.assertTrue((self.root/'printer_data/printer_data.py').is_file())
        self.assertFalse((self.root/'app/printer_data').exists())
        for name in ('installer','uninstaller'):
            self.assertTrue((self.root/name).is_dir())
            self.assertFalse((self.root/'app'/name).exists())
        for name in ('data','logs','temp','trash','download'):
            self.assertTrue((self.root/name).is_dir())
            self.assertFalse((self.root/'app'/name).exists())
        self.assertTrue((self.root/'backups/components').is_dir())
        for target in u.link_targets(include_firewall=False):
            self.assertEqual(os.readlink(self.root/'Link'/target.relative_to('/')),str(target))
        self.assertFalse((self.root/'Link'/u.RULE.relative_to('/')).is_symlink())
        with patch.object(u,'ROOT',self.root),patch.object(u,'remove',side_effect=lambda path:clean.shutil.rmtree(str(path))):
            u.cleanup(7)
        self.assertFalse(self.root.exists())
        self.assertFalse(any(Path(f).exists() for f in self.fs.values()))

    def test_full_manager_removal_keeps_rdp_and_apt(self):
        with patch.object(provision,'service_ready'):
            self.invoke()
        # Simulate the APT archive switch's private original-source backup.
        backup=u.LEDGER.parent/'rdp-apt-backups'/'apt-abcd1234'
        backup.parent.mkdir(mode=0o700)
        backup.mkdir(mode=0o700)
        original=backup/'0.list'
        original.write_text('deb http://deb.debian.org/debian buster main')
        original.chmod(0o600)
        # Live XRDP and APT artifacts remain outside the Manager workspace.
        live=self.base/'xrdp-supported-system-files'
        live.mkdir()
        sources=live/'sources.list'
        sources.write_text('deb https://archive.debian.org/debian buster main')
        service=live/'xrdp.service'
        service.write_text('xrdp')
        with patch.object(u,'remove',side_effect=lambda path:clean.shutil.rmtree(str(path))):
            u.cleanup(7)
        self.assertFalse(backup.parent.exists())
        self.assertFalse(self.root.exists())
        self.assertEqual(sources.read_text(),'deb https://archive.debian.org/debian buster main')
        self.assertEqual(service.read_text(),'xrdp')
        self.assertFalse(any('xrdp' in ' '.join(args) or 'apt-get' in args or '3389' in args for args in self.commands))

    def test_removal_keeps_user_links(self):
        with patch.object(provision,'service_ready'):
            self.invoke()
        replaced=self.root/'Link'/u.SERVICE.relative_to('/')
        replaced.unlink()
        other=self.base/'other'
        other.write_text('other file')
        replaced.symlink_to(other)
        with patch.object(u,'remove',side_effect=lambda path:clean.shutil.rmtree(str(path))):
            u.cleanup(7)
        self.assertEqual(os.readlink(replaced),str(other))
        self.assertEqual(other.read_text(),'other file')
        self.assertFalse((self.root/'app').exists())

    def test_links_include_ufw_receipt_when_created(self):
        def firewall():
            u.RULE.parent.mkdir()
            u.RULE.write_text('["8088/tcp"]')
        with patch.object(provision,'service_ready'),patch.object(u,'firewall',side_effect=firewall):
            self.invoke()
        link=self.root/'Link'/u.RULE.relative_to('/')
        self.assertEqual(os.readlink(link),str(u.RULE))

    def test_core_only(self):
        with patch.object(provision,'service_ready'):
            self.invoke(True)
        mods,items,_,issues=p.scan(self.root/'app')
        self.assertEqual(set(mods),{'home','settings'})
        self.assertEqual(set(items),{'home-printer','settings-file-catalog','settings-update-recovery','settings-trash','settings-user-backups','settings-work-mode','settings-interface-transfer'})
        self.assertFalse(issues)
        subprocess.check_call([sys.executable,'-B','-c',"""import runtime_paths; from card_management import manager_cards as m; import subprocess
assert len(m.sync()['items'])==7
subprocess.run(['node','--check'],input=m.web_asset(m.ROOT/'web/app.js'),check=True)
"""],cwd=str(self.root/'app/core'))

    def test_missing_service(self):
        with patch.object(provision,'service_ready',side_effect=RuntimeError('start failed')):
            with self.assertRaisesRegex(RuntimeError,'start failed'):
                self.invoke()
        self.assertFalse(self.root.exists())
        self.assertFalse(any(Path(f).exists() for f in self.fs.values()))
        self.assertIn(('systemctl','disable','--now',u.UNIT),self.commands)

    def test_after_firewall(self):
        with patch.object(provision,'service_ready'),patch.object(u,'firewall') as fw,patch.object(u,'record',side_effect=OSError('disk error')),patch.object(u,'remove_firewall') as undo:
            with self.assertRaises(OSError):
                self.invoke()
            fw.assert_called_once()
            undo.assert_called_once()
        self.assertFalse(self.root.exists())

    def test_existing(self):
        u.SERVICE.write_text('existing unit')
        with self.assertRaises(FileExistsError):
            self.invoke()
        self.assertEqual(u.SERVICE.read_text(),'existing unit')
        self.assertFalse(self.root.exists())
        u.SERVICE.unlink()
        self.root.mkdir()
        (self.root/'data').write_text('user data')
        with self.assertRaises(FileExistsError):
            self.invoke()
        self.assertEqual((self.root/'data').read_text(),'user data')

    def test_printing(self):
        with patch.object(clean.c,'idle',side_effect=RuntimeError('busy')):
            with self.assertRaisesRegex(RuntimeError,'busy'):
                self.invoke()
        self.assertEqual(self.commands,[])
        self.assertFalse(self.root.exists())
