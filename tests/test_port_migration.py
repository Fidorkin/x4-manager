"""Simulate Manager-only systemd and UFW; no actual services, network or disk changes."""
import json
import os
from pathlib import Path
import shlex
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from installer.system import port_migration as m, provision as p
from uninstaller import cleanup as u
from installer.system.service_control import service_port


class PortMigration(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root=Path(work.name)
        state=root/'state';state.mkdir(mode=0o700)
        service=root/'x4-manager-home.service'
        self.old_unit='ExecStart=/usr/bin/python3 -B /home/mks/x4-manager/app/core/home_install.py start\n'
        self.new_unit=self.old_unit.replace('start\n','start --port 8888\n')
        helper=root/'helper';helper.write_text('verified helper')
        sudoers=root/'sudoers';sudoers.write_text('verified policy')
        service.write_text(self.old_unit)
        self.old_rule=['in','on','eth0','proto','tcp','from','192.168.1.0/24','to','any','port','8088','comment','x4-manager-'+'1'*32]
        self.manual=['allow','22/tcp']
        self.rules=[['allow',*self.old_rule],self.manual[:]]
        self.commands=[];self.running=8088;self.conflict=False;self.fail_new=False
        receipt=state/'ufw.json';receipt.write_text(json.dumps(self.old_rule))
        ledger=state/'changes.json'
        old_hash=m.sha(self.old_unit.encode());new_hash=m.sha(self.new_unit.encode())
        self.original={str(service):old_hash,str(helper):u.digest(helper),str(sudoers):u.digest(sudoers),'firewall':self.old_rule}
        ledger.write_text(json.dumps(self.original))
        self.journal=state/m.JOURNAL
        for mock in (patch.multiple(u,ROOT=root,SERVICE=service,SUDOERS=sudoers,HELPER=str(helper),RULE=receipt,LEDGER=ledger,
                                      LEGACY_SERVICE_HASH=old_hash,SERVICE_HASH=new_hash),
                     patch.object(u,'run',side_effect=self.command),patch.object(u,'idle'),
                     patch.object(u.shutil,'which',return_value='ufw'),
                     patch.object(p,'SERVICE_TEXT',self.new_unit),patch.object(p,'service_ready',side_effect=self.health),
                     patch.object(m,'installed_version',return_value='0.52.11-dev')):
            mock.start();self.addCleanup(mock.stop)
        u.system_links.create(u.ROOT, u.link_targets())

    def command(self,*args,**kwargs):
        self.commands.append(args)
        result=''
        if args[:2]==('systemctl','show'):
            result='FragmentPath='+str(u.SERVICE)+'\nDropInPaths=\nUser=mks\nNeedDaemonReload=no\nLoadState=loaded\n'
        elif args[:2]==('systemctl','stop'):
            self.running=None
        elif args[:2]==('systemctl','start'):
            self.running=service_port(u.SERVICE)
        elif args[:2]==('systemctl','daemon-reload'):
            pass
        elif args[0]=='ss':
            port=int(args[-1].rsplit(':',1)[1])
            if self.running==port or self.conflict and port==8888:
                result='LISTEN 0 5 192.168.1.10:'+str(port)+' 0.0.0.0:*'
        elif args[0]=='ip':
            result='2: eth0 inet 192.168.1.10/24 scope global'
        elif args[:2]==('ufw','status'):
            result='Status: active'
        elif args[:3]==('ufw','show','added'):
            result='\n'.join('ufw '+' '.join(shlex.quote(x) for x in r) for r in self.rules)
        elif args[:2]==('ufw','allow'):
            self.rules.append(list(args[1:]))
        elif args[:3]==('ufw','--force','delete'):
            self.rules.remove(list(args[3:]))
        else:
            raise AssertionError(args)
        return SimpleNamespace(stdout=result)

    def health(self,host,version,port=8888):
        if self.running!=port or self.fail_new and port==8888:
            raise RuntimeError('health failed')

    def migrate(self):
        m.migrate(u,p,owner=os.geteuid())

    def recover(self):
        m.recover(u,p,owner=os.geteuid())

    def assert_old(self):
        self.assertEqual(self.running,8088)
        self.assertEqual(u.SERVICE.read_text(),self.old_unit)
        self.assertEqual(json.loads(u.LEDGER.read_text()),self.original)
        self.assertEqual(json.loads(u.RULE.read_text()),self.old_rule)
        self.assertEqual(self.rules,[['allow',*self.old_rule],self.manual])
        self.assertFalse(self.journal.exists())
        u.verify()

    def assert_new(self):
        self.assertEqual(self.running,8888)
        self.assertEqual(u.SERVICE.read_text(),self.new_unit)
        rule=json.loads(u.RULE.read_text())
        self.assertIn('8888',rule)
        self.assertEqual(self.rules,[self.manual,['allow',*rule]])
        self.assertFalse(self.journal.exists())
        for target in u.link_targets(include_firewall=u.RULE.is_file()):
            self.assertEqual(os.readlink(u.ROOT/'Link'/Path(target).relative_to('/')),str(target))
        u.verify()

    def test_move_and_repeat(self):
        self.migrate();self.assert_new()
        count=len(self.commands)
        self.migrate();self.assertEqual(len(self.commands),count)
        u.remove_firewall();self.assertEqual(self.rules,[self.manual])

    def test_occupied(self):
        self.conflict=True
        with self.assertRaisesRegex(RuntimeError,'already in use'):self.migrate()
        self.assert_old()
        self.assertFalse(any(c[:2]==('systemctl','stop') for c in self.commands))

    def test_new_start_fails(self):
        self.fail_new=True
        with self.assertRaisesRegex(RuntimeError,'health failed'):self.migrate()
        self.assert_old()

    def test_deny_policy_preserved(self):
        rule=['deny','8888/tcp'];self.rules.append(rule)
        with self.assertRaisesRegex(ValueError,'blocks'):self.migrate()
        self.rules.remove(rule);self.assert_old()

    def test_disk_failures_before_commit(self):
        for name in ('unit','ufw','ledger','journal'):
            with self.subTest(name=name):
                real=p.durable_write;fired=[]
                def write(path,data,mode):
                    match=(name=='unit' and path==u.SERVICE or name=='ufw' and path==u.RULE
                           or name=='ledger' and path==u.LEDGER or name=='journal' and path==self.journal and b'committed' in data)
                    if match and not fired:
                        fired.append(True);raise OSError('disk error')
                    return real(path,data,mode)
                with patch.object(p,'durable_write',side_effect=write):
                    with self.assertRaisesRegex(OSError,'disk error'):self.migrate()
                self.assertTrue(fired);self.assert_old()

    def test_resume_prepared_and_committed(self):
        # Simulate hard interruption by preventing in-process recovery.
        real=m.recover
        write=p.durable_write
        def fail_before_commit(path,data,mode):
            if path==self.journal and b'committed' in data:raise OSError('power lost')
            return write(path,data,mode)
        with patch.object(p,'durable_write',side_effect=fail_before_commit),patch.object(m,'recover',side_effect=OSError('power lost')):
            with self.assertRaises(OSError):self.migrate()
        self.assertTrue(self.journal.exists())
        self.recover();self.assert_old()
        with patch.object(m,'recover',side_effect=OSError('power lost')):
            with self.assertRaises(OSError):self.migrate()
        self.assertEqual(json.loads(self.journal.read_text())['phase'],'committed')
        self.recover();self.assert_new()

    def test_committed_retry_after_link_failure(self):
        target = u.ROOT/'Link'/u.SERVICE.relative_to('/')
        target.unlink()
        target.write_text('user file')
        with self.assertRaises(FileExistsError):
            self.migrate()
        self.assertEqual(json.loads(self.journal.read_text())['phase'],'committed')
        self.assertEqual(target.read_text(),'user file')
        # Preserve the conflicting user file and retry the transaction.
        target.rename(target.with_name(target.name+'.saved'))
        self.migrate()
        self.assert_new()
        self.assertEqual(target.with_name(target.name+'.saved').read_text(),'user file')

    def test_manual_policy_never_removed(self):
        self.rules=[['allow','8088/tcp'],['allow','8888/tcp'],self.manual]
        u.RULE.unlink();self.original['firewall']=None;u.LEDGER.write_text(json.dumps(self.original))
        self.migrate()
        self.assertEqual(self.rules,[['allow','8088/tcp'],['allow','8888/tcp'],self.manual])
        self.assertFalse(u.RULE.exists());u.verify()
