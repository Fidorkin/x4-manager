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
        self.mods = self.app / 'modules'
        self.src = self.mods / 'System/Klipper'

    def test_move(self):
        self.assertEqual(len(r.scan(self.app)[1]),12)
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
        code = """import manager_cards as m
assert len(m.sync()['items'])==12
for name in ['index.html','app.js']:
 data=m.web_asset(m.ROOT/'web'/name)
 (m.ROOT.parent/name).write_bytes(data)"""
        subprocess.check_call([sys.executable,'-c',code],cwd=str(self.app/'core'))
        page = (self.app/'index.html').read_text()
        self.assertEqual(page.count('data-order-id="system-klipper"'),1)
        self.assertIn('system-klipper',page.split('data-view="'+r.alias(uid)+'"')[1].split('</section>')[0])
        subprocess.check_call(['node','--check',str(self.app/'app.js')])

    def test_favorites(self):
        target=self.mods/'Печать'
        target.mkdir()
        self.src.rename(target/'Klipper')
        r.init(target)
        key=r.alias(r.read(target/'module.json')['id'])
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('favorites.mjs')),str(js),key])

    def test_order_handles(self):
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('ordering.mjs')),str(js)])
        self.assertNotIn('На телефоне используйте стрелки',(self.app/'core/web/index.html').read_text())

    def test_history(self):
        for item in r.scan(self.app)[1].values():
            self.assertEqual(item['history'][0]['version'],item['version'])
            self.assertEqual(item['history'][0]['dateKind'],'migration')
            self.assertEqual(item['history'][0]['date'],'2026-12-14')
        self.src.rename(self.mods/'Equipment/Renamed')
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('history.mjs')),str(js)])

    def test_history_migration(self):
        original=r.read(self.src/'history.json')
        old=[{k:v for k,v in original[0].items() if k not in ('date','dateKind')}]
        r.write(self.src/'history.json',old)
        custom=[dict(version='0.1.13-dev',notes={'ru':'Моя запись'})]
        r.write(self.mods/'System/Linux/history.json',custom)
        dst=self.app.parent/'next'
        build(dst,self.app)
        self.assertEqual(r.read(dst/'modules/System/Klipper/history.json'),original)
        self.assertEqual(r.read(dst/'modules/System/Linux/history.json'),custom)

    def test_dependency_warnings(self):
        js=self.app/'rendered.js'
        js.write_bytes(r.render(self.app/'core/web/app.js',{}))
        subprocess.check_call(['node',str(Path(__file__).with_name('dependencies.mjs')),str(js)])

    def test_faults(self):
        shutil.copytree(str(self.src),str(self.mods/'Equipment/Copy'))
        (self.mods/'System/Broken').mkdir()
        (self.mods/'link').symlink_to(self.src)
        _,items,_,issues = r.scan(self.app)
        self.assertEqual(len(items),12)
        self.assertEqual(len(issues),2)
        self.assertTrue(any('Equipment/Copy' in x and 'System/Klipper' in x for x in issues))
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
        self.assertEqual(len(r.scan(self.app)[1]),11)
