import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.build import build, registry as r


class DevTree(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name) / 'app'
        build(self.app)
        self.mods = self.app / 'core/modules'
        self.src = self.mods / 'system/klipper'

    def test_rdp_diagnostics_packaged_source(self):
        source = Path(__file__).resolve().parents[1] / 'api/rdp/rdp_diagnostics.py'
        self.assertEqual((self.app / 'api/rdp/rdp_diagnostics.py').read_bytes(), source.read_bytes())

    def test_move(self):
        self.assertEqual(len(r.scan(self.app)[1]),20)
        dest = self.mods / 'Мои карточки'
        dest.mkdir()
        original = r.scan(self.app)
        uid = r.read(dest / 'module.json')['id']
        (self.src / 'data/preferences').write_text('kept')
        self.src.rename(dest / 'Renamed')
        dest.rename(self.mods / 'Test')
        aliases,items,paths,issues = r.scan(self.app)
        self.assertFalse(issues)
        self.assertEqual(items['system-klipper']['module'],r.alias(uid))
        self.assertEqual((paths['x4.extension.klipper'] / 'data/preferences').read_text(),'kept')
        code = """import runtime_paths; from card_management import manager_cards as m
assert len(m.sync()['items'])==20
for name in ['index.html','app.js']:
 data=m.web_asset(m.ROOT/'web'/name)
 (m.ROOT.parent/name).write_bytes(data)"""
        subprocess.check_call([sys.executable,'-c',code],cwd=str(self.app/'core'))
        page = (self.app/'index.html').read_text()
        self.assertEqual(page.count('data-order-id="system-klipper"'),1)
        self.assertIn('system-klipper',page.split('data-view="'+r.alias(uid)+'"')[1].split('</section>')[0])
        subprocess.check_call(['node','--check',str(self.app/'app.js')])

    def test_emmc_real_renderer(self):
        code = """import runtime_paths; from card_management import manager_cards as m; import pathlib,portable
root=pathlib.Path.cwd().parent
assert not portable.snapshot(root,m.BUILTIN_HASHES)[3]
js=m.render_interface.render(pathlib.Path('web/app.js').absolute(),m.BUILTIN_HASHES)
html=m.render_interface.render(pathlib.Path('web/index.html').absolute(),m.BUILTIN_HASHES)
assert b'emmc-delete' in js and b'data-emmc-tab="clean"' in html
(root/'rendered.js').write_bytes(js)
"""
        subprocess.check_call([sys.executable,'-c',code],cwd=str(self.app/'core'))
        subprocess.check_call(['node','--check',str(self.app/'rendered.js')])
        subprocess.check_call(['node',str(Path(__file__).with_name('emmc_capacity_ui.mjs')),str(self.app/'rendered.js')])
        subprocess.check_call(['node',str(Path(__file__).with_name('emmc_maintenance_ui.mjs'))])

    def test_favorites(self):
        target=self.mods/'Печать'
        target.mkdir()
        self.src.rename(target/'klipper')
        r.init(target)
        key=r.alias(r.read(target/'module.json')['id'])
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{})+(self.mods/'Settings/interface_transfer/init.js').read_bytes())
        subprocess.check_call(['node',str(Path(__file__).with_name('favorites.mjs')),str(js),key])
        subprocess.check_call(['node',str(Path(__file__).with_name('preferences.mjs')),str(js)])

    def test_order_handles(self):
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('ordering.mjs')),str(js)])
        self.assertNotIn('На телефоне используйте стрелки',(self.app/'core/web/index.html').read_text())

    def test_settings_layout_id_and_history(self):
        page = r.render(self.app/'core/web/index.html',{}).decode()
        self.assertIn('data-order-id="settings-layout" data-layout-only',page)
        self.assertEqual(page.count('data-order-id="settings-layout"'),1)
        self.assertIn('<div class="nav-module nav-settings">',page)
        self.assertIn('data-page="settings"',page.split('<div class="nav-module nav-settings">',1)[1].split('</div>',1)[0])
        js = r.render(self.app/'core/web/app.js',{}).decode()
        self.assertIn('"settings-layout": {"version":',js)
        self.assertIn('article.card[data-order-id]:not([data-layout-only])',js)

    def test_history(self):
        for code,item in r.scan(self.app)[1].items():
            self.assertEqual(item['history'][0]['version'],item['version'])
            if code in ('home-printer','system-linux'):
                self.assertEqual(item['history'][0]['date'],'2027-01-01' if code=='home-printer' else '2026-12-29')
                self.assertEqual(item['history'][-1]['dateKind'],'migration')
            elif code in ('equipment-emmc','system-diagnostics','system-rdp','development-diagnostic-export'):
                self.assertEqual(item['history'][0]['date'],'2027-01-01' if code=='equipment-emmc' else '2026-12-27' if code in ('system-rdp','settings-file-catalog') else '2026-12-20')
                self.assertNotEqual(item['history'][0].get('dateKind'),'migration')
                self.assertEqual(item['history'][-1]['date'],'2026-12-14')
            elif code in ('system-klipper','system-fluidd'):
                self.assertEqual(item['history'][0]['date'],'2026-12-27')
                self.assertNotEqual(item['history'][0].get('dateKind'),'migration')
                self.assertEqual(item['history'][-1]['dateKind'],'migration')
                self.assertEqual(item['history'][-1]['date'],'2026-12-14')
            elif code=='settings-file-catalog':
                self.assertEqual(item['history'][0]['date'],'2026-12-29' if code=='equipment-emmc' else '2026-12-27' if code in ('system-rdp','settings-file-catalog') else '2026-12-20')
            elif code in ('settings-update-recovery','settings-trash','settings-user-backups','settings-work-mode','settings-interface-transfer'):
                self.assertEqual(item['history'][0]['date'],'2026-12-29' if code=='settings-update-recovery' else '2026-12-27')
                self.assertNotEqual(item['history'][0].get('dateKind'),'migration')
            elif code.startswith('macros-'):
                self.assertEqual(item['history'][0]['date'],'2027-01-02')
            else:
                self.assertEqual(item['history'][0]['dateKind'],'migration')
                self.assertEqual(item['history'][0]['date'],'2026-12-14')
        self.src.rename(self.mods/'equipment/Renamed')
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('history.mjs')),str(js)])

    def test_history_migration(self):
        historical=self.mods/'system/firmware/history.json'
        original=r.read(historical)
        old=[{k:v for k,v in original[0].items() if k not in ('date','dateKind')}]
        r.write(historical,old)
        custom=[dict(version='0.1.14-dev',notes={'ru':'Моя запись'})]
        r.write(self.mods/'system/linux/history.json',custom)
        dst=self.app.parent/'next'
        build(dst,self.app)
        self.assertEqual(r.read(dst/'core/modules/system/firmware/history.json'),original)
        self.assertEqual(r.read(dst/'core/modules/system/linux/history.json'),custom)

    def test_dependency_warnings(self):
        js=self.app/'rendered.js'
        shell=self.app/'core/web/app.js'
        shell.write_bytes(shell.read_bytes()+(self.mods/'Settings/components.js').read_bytes())
        js.write_bytes(r.render(shell,{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('dependencies.mjs')),str(js)])
        subprocess.check_call(['node',str(Path(__file__).with_name('components_render.mjs')),str(js)])

    def test_diagnostics(self):
        for file,reason in [('extension.json','badManifest'),('history.json','badHistory'),('languages/en.json','badTranslation')]:
            with self.subTest(file=file):
                target=self.src/file
                old=target.read_bytes()
                target.write_text('broken test content')
                problems=[]
                _,active,_,_=r.snapshot(self.app,{},problems=problems,initialize=False)
                self.assertEqual(len(active),19)
                self.assertEqual(problems,[dict(path='core/modules/system/klipper/'+file,reason=reason)])
                self.assertEqual(target.read_text(),'broken test content')
                target.write_bytes(old)
        problems=[]
        r.snapshot(self.app,{},problems=problems)
        self.assertEqual(problems,[])

    def test_bad_copy_does_not_hide_original(self):
        copy=self.mods/'equipment/BadCopy'
        shutil.copytree(self.src,copy)
        meta=r.read(copy/'extension.json')
        meta['requires']='invalid'
        r.write(copy/'extension.json',meta)
        problems=[]
        _,items,paths,_=r.scan(self.app,problems=problems)
        self.assertEqual(len(items),20)
        self.assertEqual(paths['x4.extension.klipper'],self.src)
        self.assertEqual(problems[0]['path'],'core/modules/equipment/BadCopy/extension.json')

    def test_renderer_and_dependencies(self):
        file=self.mods/'system/linux/extension.json'
        data=r.read(file)
        data['requires']=['x4.extension.klipper']
        r.write(file,data)
        problems=[]
        _,active,parts,_=r.snapshot(self.app,{'system-klipper':{'card.html':'incorrect'}},problems=problems)
        self.assertEqual(problems,[dict(path='core/modules/system/klipper/card.html',reason='badRenderer')])
        self.assertNotIn('system-klipper',active)
        self.assertNotIn('system-linux',active)
        self.assertEqual(set(parts),set(active))

    def test_faults(self):
        shutil.copytree(str(self.src),str(self.mods/'equipment/Copy'))
        (self.mods/'system/Broken').mkdir()
        (self.mods/'link').symlink_to(self.src)
        _,items,_,issues = r.scan(self.app)
        self.assertEqual(len(items),20)
        self.assertEqual(len(issues),2)
        self.assertTrue(any('equipment/Copy' in x and 'system/klipper' in x for x in issues))
        r.write(self.src/'languages/de.json',{'custom':'Hallo'})
        self.assertEqual(r.language(self.src,'de')['title'],r.language(self.src,'en')['title'])
        self.assertEqual(r.language(self.src,'de')['custom'],'Hallo')

    def test_partial_language(self):
        p = self.src
        r.write(self.app/'core/languages/de.json',{'theme':'Design'})
        r.write(p/'languages/de.json',{'title':'Test DE'})
        _,items,_,issues = r.scan(self.app)
        self.assertFalse(issues)
        self.assertEqual(items['system-klipper']['locales']['de']['title'],'Test DE')
        self.assertEqual(items['system-klipper']['locales']['de']['notChecked'],'Not checked')
        html = r.render(self.app/'core/web/index.html',{}).decode()
        self.assertIn('data-language="de"',html)
        data = r.read(p/'languages/en.json')
        data['title'] = {}
        r.write(p/'languages/en.json',data)
        self.assertEqual(len(r.scan(self.app)[1]),19)

    def test_partial_nested_translation(self):
        core=self.app/'core'
        r.write(core/'languages/de.json',{'statusLabels':{'verified':'Geprüft','blocked':' '}})
        dest=self.mods/'equipment/Diagnose'
        (self.mods/'system/diagnostics').rename(dest)
        file=dest/'languages/de.json'
        custom={'title':'Diagnose','serviceStates':{'active':'Aktiv','failed':'','inactive':False},
                'requirements':{'root_privileges':'Adminrechte','confirm_linux_release':[]},
                'unknown':None}
        r.write(file,custom)
        _,items,_,issues=r.scan(self.app)
        self.assertFalse(issues)
        labels=items['system-diagnostics']['locales']['de']
        english=r.read(dest/'languages/en.json')
        self.assertEqual(labels['serviceStates'],dict(english['serviceStates'],active='Aktiv'))
        self.assertEqual(labels['requirements'],dict(english['requirements'],root_privileges='Adminrechte'))
        self.assertEqual(labels['title'],'Diagnose')
        self.assertEqual(r.read(file),custom)
        self.assertEqual(r.language(core,'de')['statusLabels'],
                         dict(r.language(core,'en')['statusLabels'],verified='Geprüft'))
        r.write(file,{'title':{},'serviceStates':'wrong','description':'Beschreibung'})
        labels=r.metadata(dest,'extension',['en','de'])['locales']['de']
        self.assertEqual(labels['title'],english['title'])
        self.assertEqual(labels['description'],'Beschreibung')
        self.assertEqual(labels['serviceStates'],english['serviceStates'])
