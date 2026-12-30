import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import shlex
import json

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from uninstaller import cleanup as u


class Firewall(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rules=[]
        self.changes=[]
        self.active=True
        self.address='192.168.1.23'
        self.receipt=Path(tmp.name)/'state/ufw.json'
        for mock in (patch.object(u,'RULE',self.receipt),
                     patch.object(u.shutil,'which',return_value='ufw'),
                     patch.object(u,'run',side_effect=self.command)):
            mock.start()
            self.addCleanup(mock.stop)

    def command(self,*args,**unused):
        if args[:2]==('ufw','status'):
            out='Status: '+('active' if self.active else 'inactive')
        elif args==('ufw','show','added'):
            out='Added user rules:\n'+'\n'.join('ufw '+' '.join(shlex.quote(s) for s in r) for r in self.rules)
        elif args[0]=='ss':
            out='LISTEN 0 5 '+self.address+':8888 0.0.0.0:*'
        elif args[0]=='ip':
            out='2: eth0 inet '+self.address+'/24 scope global'
        elif args[:2]==('ufw','allow'):
            self.changes.append('add')
            self.rules.append(list(args[1:]))
            out='Rule added'
        elif args[:3]==('ufw','--force','delete'):
            self.changes.append('delete')
            self.rules.remove(list(args[3:]))
            out='Rule deleted'
        else:
            raise AssertionError(args)
        return SimpleNamespace(stdout=out)

    def test_existing(self):
        for row in (['allow','8888/tcp'],['allow','8888','comment','manual']):
            self.rules=[row[:]]
            u.firewall()
            u.remove_firewall()
            self.assertEqual(self.rules,[row])
            self.assertEqual(self.changes,[])

    def test_denied(self):
        self.rules=[['deny','in','to','any','port','8888']]
        with self.assertRaises(ValueError):u.firewall()
        self.assertEqual(self.changes,[])

    def test_owned(self):
        self.rules=[['allow','22/tcp']]
        u.firewall()
        data=json.loads(self.receipt.read_text())
        self.assertIn('192.168.1.0/24',data)
        self.assertIn('eth0',data)
        self.assertIn('8888',data)
        u.remove_firewall()
        u.remove_firewall()
        self.assertEqual(self.changes,['add','delete'])
        self.assertEqual(self.rules,[['allow','22/tcp']])

    def test_replaced(self):
        u.firewall()
        self.rules=[['allow','8888/tcp','comment','user']]
        u.remove_firewall()
        self.assertEqual(self.changes,['add'])
        self.assertEqual(self.rules[0][-1],'user')

    def test_disabled_or_public(self):
        self.active=False
        u.firewall()
        self.active=True
        self.address='203.0.113.1'
        with self.assertRaises(ValueError):
            u.firewall()
        self.assertEqual(self.changes,[])
