import subprocess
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

    def test_extension_translations_after_move(self):
        old,kit,new,again=[self.root/x for x in ('old','kit','new','again')]
        build(old)
        build(kit)
        folder=Path('core/modules/equipment/Мой Klipper')
        local=old/folder
        (old/'core/modules/system/klipper').rename(local)
        stock=kit/'core/modules/system/klipper'
        p.write(local/'languages/en.json',{'title':'Custom','nested':{'keep':'Mine'}})
        p.write(stock/'languages/en.json',{'title':'Default','nested':{'keep':'Default','add':'New'}})
        p.write(stock/'languages/de.json',{'title':'Dienst'})
        (local/'languages/ru.json').write_text('{')
        p.write(local/'languages/lv.json',{'title':'Mans'})
        p.write(local/'extension.json',dict(p.read(local/'extension.json'),disabled=True))
        (local/'data').mkdir(exist_ok=True)
        (local/'data/extension.json').write_text('private')
        private=old/'core/modules/equipment/data'
        private.mkdir(exist_ok=True)
        (private/'extension.json').write_text('private')
        other=old/'core/modules/system/linux'
        p.write(other/'extension.json',dict(p.read(other/'extension.json'),version='0.9.9'))
        p.write(kit/'core/modules/system/linux/languages/de.json',{'title':'Linux'})
        for page in ('Home','Settings'):
            (old/'core/modules'/page).rename(old/'core'/page)
        (old/'core/modules').rename(old/'modules')
        local=old/'modules/equipment/Мой Klipper'
        for source,target in ((old,new),(new,again)):
            subprocess.check_call([sys.executable,'-B','installer/stage.py',str(target),'--from-tree',str(source)],cwd=str(kit))
            dest=target/folder
            self.assertEqual((target/'core/modules/equipment/data/extension.json').read_text(),'private')
            self.assertEqual(p.read(dest/'languages/en.json'),{'title':'Custom','nested':{'keep':'Mine','add':'New'}})
            defaults=p.read(dest/'.defaults.json')
            self.assertEqual(defaults['en']['nested'],{'add':'New'})
            self.assertEqual(defaults['de'],{'title':'Dienst'})
            self.assertNotIn('lv',defaults)
            self.assertEqual(p.read(dest/'languages/de.json')['title'],'Dienst')
            self.assertEqual((dest/'languages/ru.json').read_text(),'{')
            self.assertEqual(p.language(dest,'ru')['title'],'Custom')
            self.assertEqual(p.read(dest/'languages/lv.json')['title'],'Mans')
            self.assertEqual((dest/'data/extension.json').read_text(),'private')
            self.assertEqual(p.read(dest/'extension.json'),p.read(local/'extension.json'))
            self.assertFalse((target/'core/modules/system/klipper').exists())
            self.assertFalse((target/'core/modules/system/linux/languages/de.json').exists())
        self.assertFalse((local/'languages/de.json').exists())


    def test_normalize_previous_factory_names(self):
        old,kit,new=[self.root/x for x in ('old','kit','new')]
        build(old)
        build(kit)
        src=old/'core/modules/system/klipper'
        (src/'data/user').write_text('kept')
        src.rename(src.with_name('Klipper'))
        parent=src.parent
        parent.rename(parent.with_name('System'))
        info=p.release_file(old,'build_info.json')
        p.write(info,dict(p.read(info),installer_version='0.19.3-dev'))
        subprocess.check_call([sys.executable,'-B','installer/stage.py',str(new),'--from-tree',str(old)],cwd=str(kit))
        self.assertEqual((new/'core/modules/system/klipper/data/user').read_text(),'kept')
        self.assertTrue((old/'core/modules/System/Klipper').is_dir())
        self.assertFalse((new/'core/modules/System').exists())

    def test_resource_boundaries(self):
        old,kit,new=[self.root/x for x in ('old','kit','new')]
        build(old)
        build(kit)
        (old/'core/modules/system/klipper').rename(old/'core/modules/system/assets')
        meta=old/'core/modules/equipment/module.json'
        p.write(meta,dict(p.read(meta),version='0.9.9'))
        for module in ('system','equipment'):
            folder=kit/'core/modules'/module/'assets'
            folder.mkdir()
            (folder/'stock').touch()
        subprocess.check_call([sys.executable,'-B','installer/stage.py',str(new),'--from-tree',str(old)],cwd=str(kit))
        self.assertTrue((new/'core/modules/system/assets/extension.json').is_file())
        self.assertFalse((new/'core/modules/system/assets/stock').exists())
        self.assertFalse((new/'core/modules/equipment/assets').exists())

    def test_module_resources(self):
        old,kit,new=[self.root/x for x in ('old','kit','new')]
        build(old)
        build(kit)
        previous=old/'core/modules/Моя система'
        (old/'core/modules/system').rename(previous)
        (previous/'klipper').rename(old/'core/modules/equipment/klipper')
        p.write(previous/'module.json',dict(p.read(previous/'module.json'),disabled=True))
        stock=kit/'core/modules/system'
        for folder in (previous,stock):
            (folder/'assets/icons').mkdir(parents=True)
            (folder/'assets/icons/logo').write_text(folder.name)
        (previous/'assets/block').write_text('keep')
        (stock/'assets/block').mkdir()
        (stock/'assets/icons/new').write_text('new')
        (stock/'info.txt').write_text('info')
        (stock/'data').mkdir(exist_ok=True)
        (stock/'data/reset').touch()
        p.write(previous/'languages/en.json',{'title':'Custom','labels':{'a':'mine'}})
        p.write(stock/'languages/en.json',{'title':'Stock','labels':{'a':'stock','b':'new'}})
        p.write(stock/'languages/de.json',{'title':'System'})
        p.write(kit/'core/modules/Home/languages/de.json',{'title':'Start'})
        subprocess.check_call([sys.executable,'-B','installer/stage.py',str(new),'--from-tree',str(old)],cwd=str(kit))
        dest=new/'core/modules'/previous.name
        self.assertTrue(p.read(dest/'module.json')['disabled'])
        self.assertEqual(p.read(dest/'languages/en.json'),{'title':'Custom','labels':{'a':'mine','b':'new'}})
        self.assertEqual(p.read(dest/'languages/de.json')['title'],'System')
        self.assertEqual(p.read(new/'core/modules/Home/languages/de.json')['title'],'Start')
        self.assertEqual((dest/'assets/icons/logo').read_text(),previous.name)
        self.assertEqual((dest/'assets/block').read_text(),'keep')
        self.assertEqual((dest/'assets/icons/new').read_text(),'new')
        self.assertTrue((dest/'info.txt').is_file())
        self.assertFalse((previous/'info.txt').exists())
        self.assertFalse((dest/'data/reset').exists())
        self.assertFalse((dest/'klipper').exists())
        self.assertTrue((new/'core/modules/equipment/klipper').is_dir())
        self.assertFalse((new/'core/modules/system').exists())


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
        self.assertEqual((new/'core/modules/equipment/klipper/data/sample').read_text(),'123')
        (new/'core/api_server.py').unlink()
        rebuilt = self.root/'recovery'
        build(rebuilt,new)
        self.assertTrue((rebuilt/'core/api_server.py').is_file())
        self.assertEqual((rebuilt/'core/modules/equipment/klipper/data/sample').read_text(),'123')

    def test_legacy_version_upgrade_preserves_only_user_changes(self):
        old,kit,new=[self.root/x for x in ('legacy','kit','new')]
        bootstrap(old)
        build(kit)
        folder=old/'modules/development/development-diagnostic-export'
        moved=old/'modules/equipment'/folder.name
        folder.rename(moved)
        local=p.read(moved/'locales/ru.json')
        local['title']='Мои данные'
        local['custom_label']='Личная строка'
        p.write(moved/'locales/ru.json',local)
        p.write(moved/'locales/lv.json',{'title':'Mani dati'})
        meta=p.read(moved/'extension.json')
        p.write(moved/'extension.json',dict(meta,disabled=True))
        (moved/'data').mkdir()
        (moved/'data/me').write_text('private')
        (moved/'note.txt').write_text('custom')
        before=(moved/'client.js').read_bytes()
        factory=kit/'core/modules/development/diagnostic_export'
        build(new,old)
        dest=new/'core/modules/equipment/diagnostic_export'
        self.assertEqual(p.read(dest/'extension.json'),dict(p.read(factory/'extension.json'),disabled=True))
        self.assertEqual((dest/'client.js').read_bytes(),(factory/'client.js').read_bytes())
        self.assertNotEqual(before,(dest/'client.js').read_bytes())
        self.assertEqual((moved/'client.js').read_bytes(),before)
        self.assertEqual(p.read(dest/'languages/ru.json')['title'],'Мои данные')
        self.assertEqual(p.read(dest/'languages/ru.json')['custom_label'],'Личная строка')
        self.assertEqual(p.read(dest/'languages/en.json'),p.read(factory/'languages/en.json'))
        self.assertEqual(p.read(dest/'languages/lv.json'),{'title':'Mani dati'})
        self.assertEqual((dest/'data/me').read_text(),'private')
        self.assertEqual((dest/'note.txt').read_text(),'custom')
        self.assertFalse((new/'core/modules/development/diagnostic_export').exists())

    def test_legacy_version_upgrade_rejects_modified_factory_and_unknown_release(self):
        old=self.root/'legacy'
        bootstrap(old)
        folder=old/'modules/development/development-diagnostic-export'
        script=folder/'client.js'
        original=script.read_bytes()
        script.write_bytes(original+b'\n// local modified executable\n')
        with self.assertRaisesRegex(ValueError,'Review modified files'):
            build(self.root/'tampered',old)
        self.assertFalse((self.root/'tampered').exists())
        self.assertTrue(script.read_bytes().endswith(b'// local modified executable\n'))
        script.write_bytes(original)
        manifest=folder/'extension.json'
        meta=p.read(manifest)
        p.write(manifest,dict(meta,version='9.0.0'))
        with self.assertRaisesRegex(ValueError,'Legacy release differs'):
            build(self.root/'future',old)
        self.assertFalse((self.root/'future').exists())
        self.assertEqual(p.read(manifest)['version'],'9.0.0')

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
