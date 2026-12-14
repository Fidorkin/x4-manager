import tempfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.build import bootstrap,build,registry as p
from uninstaller import cleanup as u


class Migration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_existing(self):
        old = self.root/'old'
        bootstrap(old)
        src = old/'modules/system/system-klipper'
        dest = old/'modules/equipment/system-klipper'
        src.rename(dest)
        p.write(dest/'locales/ru.json',{'title':'Мой Klipper'})
        (dest/'data').mkdir()
        (dest/'data/sample').write_text('123')
        new = self.root/'new'
        build(new,old)
        self.assertTrue(dest.exists())
        self.assertEqual(p.scan(new)[1]['system-klipper']['ru'],'Мой Klipper')
        self.assertEqual((new/'modules/Equipment/Klipper/data/sample').read_text(),'123')
        (new/'core/api_server.py').unlink()
        rebuilt = self.root/'recovery'
        build(rebuilt,new)
        self.assertTrue((rebuilt/'core/api_server.py').is_file())
        self.assertEqual((rebuilt/'modules/Equipment/Klipper/data/sample').read_text(),'123')

    def test_cleanup(self):
        for owned in (True,False):
            root = self.root/str(owned)
            root.mkdir()
            fs = {k:root/k for k in ('RULE','LEDGER','SERVICE','SUDOERS','HELPER')}
            for key in ('SERVICE','SUDOERS','HELPER'):
                fs[key].write_text(key)
            if owned:
                p.write(fs['RULE'],['in','port','8088'])
            with patch.multiple(u,ROOT=root, SERVICE_HASH=u.digest(fs['SERVICE']),**fs),patch.object(u,'run') as run,patch.object(u,'idle'),patch.object(u.subprocess,'run') as proc:
                proc.return_value.returncode=1
                u.record()
                fs['SERVICE'].write_text('foreign service')
                with self.assertRaises(ValueError):
                    u.cleanup(1)
                run.assert_not_called()
                fs['SERVICE'].write_text('SERVICE')
                u.cleanup(1)
                firewall = [c[0] for c in run.call_args_list if c[0][0]=='ufw']
                self.assertEqual(firewall,[('ufw','--force','delete','allow','in','port','8088')] if owned else [])
