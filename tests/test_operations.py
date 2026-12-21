import sys
import time
import unittest
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.build import build,registry as p
from installer.update import components as c


class Operations(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.app = self.root/'app'
        build(self.app)
        self.rel = 'core/modules/system/klipper'
        self.src = self.app/self.rel
        (self.src/'data/value').write_text('kept')
        self.zip = self.root/'card.zip'
        self.run_op('export',self.rel,self.zip)
        guard = patch.object(c,'idle')
        self.idle = guard.start()
        self.addCleanup(guard.stop)

    def run_op(self,*args):
        return c.action(self.app,*args)

    def test_trash(self):
        ident = self.run_op('trash',self.rel)
        self.src.parent.rename(self.app/'core/modules/Other')
        self.run_op('restore',ident)
        self.assertEqual((self.app/'core/modules/Other/klipper/data/value').read_text(),'kept')
        ident = self.run_op('trash','core/modules/Other/klipper')
        c.tidy(self.app,time.time()+c.WEEK-10)
        self.assertTrue((self.app/'trash'/ident).exists())
        c.tidy(self.app,time.time()+c.WEEK+1)
        self.assertFalse((self.app/'trash'/ident).exists())

    def test_restore_elsewhere(self):
        token=self.run_op('trash',self.rel)
        self.run_op('disable','core/modules/system')
        with self.assertRaises(ValueError):
            self.run_op('restore',token)
        dest=self.run_op('create-module','Печать')
        self.run_op('restore',token,dest)
        moved=self.app/dest/'klipper'
        self.assertEqual(p.scan(self.app)[2]['x4.extension.klipper'],moved)
        self.assertEqual((moved/'data/value').read_text(),'kept')
        self.assertFalse((self.app/'trash'/token).exists())

    def test_restore_collision(self):
        token=self.run_op('trash',self.rel)
        occupied=self.app/'core/modules/equipment/klipper'
        occupied.mkdir()
        with self.assertRaises(FileExistsError):
            self.run_op('restore',token,'core/modules/equipment')
        occupied.rmdir()
        import shutil
        shutil.copytree(self.app/'trash'/token/'extension',occupied)
        self.run_op('disable','core/modules/equipment/klipper')
        with self.assertRaises(FileExistsError):
            self.run_op('restore',token)
        self.assertTrue((self.app/'trash'/token/'extension/data/value').is_file())

    def test_discard_guard(self):
        token=self.run_op('trash',self.rel)
        self.idle.side_effect=RuntimeError('busy')
        with self.assertRaises(RuntimeError):
            self.run_op('discard',token)
        self.idle.side_effect=None
        with self.assertRaises(ValueError):
            self.run_op('discard','../modules')
        self.assertTrue((self.app/'trash'/token).exists())
        self.run_op('discard',token)
        self.assertFalse((self.app/'trash'/token).exists())

    def test_unrelated_trash_contents(self):
        token=self.run_op('trash',self.rel)
        other=self.app/'trash'/token/'other'
        other.write_text('keep')
        with self.assertRaises(ValueError):
            self.run_op('discard',token)
        c.tidy(self.app,time.time()+c.WEEK+1)
        self.assertEqual(other.read_text(),'keep')

    def test_archive(self):
        new = self.run_op('install','core/modules/equipment',self.zip)
        self.assertTrue(p.metadata(self.app/new,'extension')['id'].startswith('local.'))
        self.assertFalse((self.app/new/'data/value').exists())
        self.run_op('disable',new)
        self.assertEqual(len(p.scan(self.app)[1]),14)
        self.run_op('enable',new)
        self.assertEqual(len(p.scan(self.app)[1]),15)
        self.run_op('purge',new)
        self.assertFalse((self.app/new).exists())
        with zipfile.ZipFile(str(self.zip),'w') as archive:
            archive.writestr('../outside','bad')
        with self.assertRaises(ValueError):
            self.run_op('install','core/modules/system',self.zip)

    def test_updates(self):
        for i in range(4):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        copies = list((self.app/'backups/x4.extension.klipper').glob('*.zip'))
        self.assertEqual(len(copies),3)
        self.run_op('rollback',self.rel,copies[-1].name)
        self.assertEqual((self.src/'data/value').read_text(),'kept')

    def test_translation_roundtrip(self):
        import shutil
        stage=self.root/'next'
        shutil.copytree(self.src,stage)
        def change(base,lang,**labels):
            file=base/'languages'/(lang+'.json')
            data=p.read(file) if file.exists() else {}
            data.update(labels)
            p.write(file,data)
        change(stage,'en',title='New title',notChecked='New status')
        (stage/'.defaults.json').unlink()
        next_zip=self.root/'next.zip'
        c.archive(stage,next_zip)
        change(self.src,'en',title='My title')
        change(self.src,'de',title='Eigener Titel')
        c.install(self.app,next_zip,self.rel,True,expected=c.checksum(next_zip))
        self.assertEqual(p.language(self.src,'en')['title'],'My title')
        self.assertEqual(p.language(self.src,'de')['notChecked'],'New status')
        self.assertEqual(p.language(self.src,'de')['title'],'Eigener Titel')
        change(self.src,'en',title='New title')
        (self.src/'languages/de.json').unlink()
        (self.src/'data/value').write_text('latest')
        uid='x4.extension.klipper'
        record=c.backup_list(self.app,uid)[0]
        dest=self.run_op('move',self.rel,'core/modules/equipment')
        self.run_op('rollback',dest,record['file'])
        target=self.app/dest
        self.assertEqual(p.language(target,'en')['title'],'Klipper')
        self.assertFalse((target/'languages/de.json').exists())
        self.assertEqual((target/'data/value').read_text(),'latest')
        self.assertEqual(len(c.backup_list(self.app,uid)),2)

    def test_nested_translation_update_and_rollback(self):
        import shutil
        stage=self.root/'next'
        shutil.copytree(self.src,stage)
        original={'keep':'old','status':'old','retired':'old','choices':['a']}
        baseline=p.read(self.src/'.defaults.json')
        baseline['en']['group']=original
        p.write(self.src/'.defaults.json',baseline)
        current=dict(baseline['en'],group=dict(original,keep='mine',choices=['custom']))
        p.write(self.src/'languages/en.json',current)
        incoming={'keep':'next','status':'next','added':'next','choices':['b']}
        p.write(stage/'languages/en.json',dict(baseline['en'],group=incoming))
        package=self.root/'nested.zip'
        c.archive(stage,package)
        c.install(self.app,package,self.rel,True,expected=c.checksum(package))
        self.assertEqual(p.language(self.src,'en')['group'],dict(incoming,keep='mine',choices=['custom']))
        self.assertEqual(p.read(self.src/'.defaults.json')['en']['group'],incoming)
        record=c.backup_list(self.app,'x4.extension.klipper')[0]
        self.run_op('rollback',self.rel,record['file'])
        self.assertEqual(p.language(self.src,'en')['group'],current['group'])


    def test_failed_install_keeps_all_backups(self):
        for _ in range(3):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        uid='x4.extension.klipper'
        old=c.backup_list(self.app,uid)
        with patch.object(c,'place',side_effect=OSError('full')),self.assertRaises(OSError):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertEqual(c.backup_list(self.app,uid),old)
        self.idle.side_effect=RuntimeError('busy')
        with self.assertRaises(RuntimeError):
            self.run_op('rollback',self.rel,old[0]['file'])
        self.assertEqual(c.backup_list(self.app,uid),old)
        with self.assertRaises(ValueError):
            self.run_op('rollback',self.rel,'../outside.zip')

    def test_guard(self):
        self.idle.side_effect = RuntimeError('busy')
        with self.assertRaises(RuntimeError):
            self.run_op('purge',self.rel)
        self.assertTrue(self.src.exists())
        with self.assertRaises(ValueError):
            self.run_op('purge','core/modules/system/../../core')

    def test_release(self):
        from installer.update.releases import permitted, apply
        self.assertFalse(permitted('blocked','developer',True))
        self.assertTrue(permitted('blocked','developer',True,True))
        self.assertFalse(permitted('development','developer'))
        self.assertTrue(permitted('test','tester'))
        self.assertFalse(permitted('test','standard'))
        info = p.read(self.src/'extension.json')
        info.update(status='current',sha256=c.checksum(self.zip))
        with patch('components.idle'):
            apply(self.app,self.rel,self.zip,info)
            info['sha256']='0'*64
            with self.assertRaises(ValueError):
                apply(self.app,self.rel,self.zip,info)

    def test_rollback_on_failure(self):
        real = p.scan
        note=self.src/'note'
        note.write_text('previous')
        def check(app, **options):
            if not note.exists():
                raise RuntimeError('post-update error')
            return real(app, **options)
        with patch.object(p,'scan',side_effect=check),self.assertRaisesRegex(RuntimeError,'post-update error'):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertEqual(note.read_text(),'previous')

    def test_update_keeps_concurrent_data_edit(self):
        uid='x4.extension.klipper'
        c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        backups=c.backup_list(self.app,uid)
        value=self.src/'data/value'
        def edit():
            if self.idle.call_count==2:
                value.write_text('changed during preparation')
        self.idle.reset_mock()
        self.idle.side_effect=edit
        with self.assertRaises(c.SelectionChanged):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertEqual(value.read_text(),'changed during preparation')
        self.assertEqual(c.backup_list(self.app,uid),backups)

    def test_detach_and_dependency(self):
        import shutil
        with self.assertRaises(ValueError):
            self.run_op('detach',self.rel)
        dest='core/modules/equipment/Copy'
        shutil.copytree(str(self.src),str(self.app/dest))
        self.run_op('detach',dest)
        self.assertEqual(len(p.scan(self.app)[1]),15)
        manifest=self.app/dest/'extension.json'
        obj=p.read(manifest)
        obj['requires']=['x4.extension.klipper']
        p.write(manifest,obj)
        self.run_op('disable',self.rel)
        self.assertEqual(len(p.scan(self.app)[1]),13)
        self.run_op('enable',self.rel)
        self.assertEqual(len(p.scan(self.app)[1]),15)

    def test_module_detach(self):
        import shutil
        module='core/modules/Копия'
        copy=self.app/module
        shutil.copytree(self.src.parent,copy)
        extra=copy/'Unique'
        p.init(extra,'extension')
        data=p.read(extra/'extension.json')
        data['requires']=['x4.module.system','x4.extension.klipper']
        p.write(extra/'extension.json',data)
        old=(self.src/'extension.json').read_bytes()
        uid=self.run_op('detach-module',module)
        self.assertTrue(uid.startswith('local.module.'))
        new=p.read(copy/'klipper/extension.json')
        self.assertTrue(new['id'].startswith('local.extension.'))
        self.assertEqual(new['fields'],[])
        self.assertIsNone(new['action'])
        self.assertEqual(p.read(extra/'extension.json')['id'],data['id'])
        self.assertEqual(p.read(extra/'extension.json')['requires'],[uid,new['id']])
        self.assertEqual((self.src/'extension.json').read_bytes(),old)
        self.assertEqual(p.scan(self.app)[3],[])
        fresh=self.root/'next'
        build(fresh,self.app)
        for file in ('data/value','languages/ru.json','languages/en.json','history.json'):
            self.assertEqual((fresh/module/'klipper'/file).read_bytes(),(self.src/file).read_bytes())
        self.assertEqual(p.scan(fresh)[2][new['id']],fresh/module/'klipper')
        with self.assertRaises(ValueError):
            self.run_op('detach-module',module)

    def test_detach_failure(self):
        import shutil
        module='core/modules/Copy'
        copy=self.app/module
        shutil.copytree(self.src.parent,copy)
        self.idle.side_effect=[None,RuntimeError('busy')]
        with self.assertRaises(RuntimeError):
            self.run_op('detach-module',module)
        self.assertEqual(p.read(copy/'module.json')['id'],'x4.module.system')
        self.assertEqual(p.read(copy/'klipper/extension.json')['id'],'x4.extension.klipper')
        self.idle.side_effect=None
        (copy/'link').symlink_to(self.src)
        with self.assertRaises(ValueError):
            self.run_op('detach-module',module)
        self.assertTrue((copy/'link').is_symlink())

    def test_conflict_inside_copy(self):
        import shutil
        module='core/modules/Copy'
        copy=self.app/module
        shutil.copytree(self.src.parent,copy)
        shutil.copytree(self.src,copy/'Extra')
        with self.assertRaises(ValueError):
            self.run_op('detach-module',module)
        self.run_op('detach',module+'/Extra')
        self.run_op('detach-module',module)
        self.assertEqual(p.scan(self.app)[3],[])

    def test_caps(self):
        logs=self.app/'logs'
        for i in range(3):
            with (logs/str(i)).open('wb') as f:
                f.truncate(4*1024*1024)
        c.tidy(self.app,time.time())
        self.assertEqual(len(list(logs.iterdir())),2)

    def test_pinned_extension_cannot_move_or_restore_elsewhere(self):
        pinned=self.src.with_name('Klipper')
        self.src.rename(pinned)
        path=str(pinned.relative_to(self.app))
        with self.assertRaises(ValueError):
            self.run_op('move',path,'core/modules/equipment')
        token=self.run_op('trash',path)
        with self.assertRaises(ValueError):
            self.run_op('restore',token,'core/modules/equipment')
        self.run_op('restore',token)
        self.assertTrue(pinned.is_dir())

    def test_move_then_reinstall(self):
        module=self.run_op('create-module','Мой модуль')
        dest=self.run_op('move',self.rel,module)
        before=p.scan(self.app)
        uid=before[1]['system-klipper']['permanent_id']
        self.assertEqual(before[2][uid],self.app/dest)
        self.assertEqual(before[3],[])
        fresh=self.root/'next'
        build(fresh,self.app)
        after=p.scan(fresh)
        self.assertEqual(after[1]['system-klipper']['module'],before[1]['system-klipper']['module'])
        self.assertEqual(after[2][uid],fresh/dest)
        self.assertEqual((fresh/dest/'data/value').read_text(),'kept')

    def test_forbidden_names(self):
        for name in ['../core','.', '/var', 'a/b','a\\b','', ' space','data.','.hidden','system']:
            with self.assertRaises((ValueError,FileExistsError)):
                self.run_op('create-module',name)

    def test_move_collision(self):
        dest=self.app/'core/modules/equipment/klipper'
        dest.mkdir()
        with self.assertRaises(FileExistsError):
            self.run_op('move',self.rel,'core/modules/equipment')
        self.assertTrue(dest.exists())
        self.assertTrue(self.src.exists())
        self.run_op('disable','core/modules/equipment')
        with self.assertRaises(ValueError):
            self.run_op('move',self.rel,'core/modules/equipment')
        with self.assertRaises(ValueError):
            self.run_op('move',self.rel,'core/modules/Settings')

    def test_data_transfer(self):
        out=self.root/'private.zip'
        (self.src/'data/Пусто').mkdir()
        (self.src/'data/Профиль').mkdir()
        (self.src/'data/Профиль/a.bin').write_bytes(bytes(range(256)))
        self.run_op('data-export',self.rel,out)
        with zipfile.ZipFile(out) as z:
            self.assertNotIn('extension.json',z.namelist())
            self.assertNotIn('languages/ru.json',z.namelist())
        with zipfile.ZipFile(self.zip) as z:
            self.assertFalse(any(f.startswith('data/') for f in z.namelist()))
        fresh=self.root/'fresh'
        build(fresh)
        dest=c.action(fresh,'move',self.rel,'core/modules/equipment')
        c.action(fresh,'data-import',dest,out)
        self.assertEqual((fresh/dest/'data/Профиль/a.bin').read_bytes(),bytes(range(256)))
        self.assertTrue((fresh/dest/'data/Пусто').is_dir())
        self.assertEqual((fresh/dest/'data/value').read_text(),'kept')

    def test_data_mismatch(self):
        out=self.root/'private.zip'
        self.run_op('data-export',self.rel,out)
        with self.assertRaises(ValueError):
            self.run_op('data-import','core/modules/system/linux',out)
        meta=p.read(self.src/'extension.json')
        meta['version']='9.9.9'
        p.write(self.src/'extension.json',meta)
        with self.assertRaises(ValueError):
            self.run_op('data-import',self.rel,out)
        self.assertEqual((self.src/'data/value').read_text(),'kept')

    def test_data_import_keeps_concurrent_edit_and_previous_backup(self):
        archive=self.root/'profile.zip'
        value=self.src/'data/value'
        self.run_op('data-export',self.rel,archive)
        value.write_text('previous')
        self.run_op('data-import',self.rel,archive)
        backup=c.previous_data(self.app,'x4.extension.klipper')
        previous=backup.read_bytes()
        def edit():
            if self.idle.call_count==2:
                value.write_text('changed during import')
        self.idle.reset_mock()
        self.idle.side_effect=edit
        with self.assertRaises(c.SelectionChanged):
            self.run_op('data-import',self.rel,archive)
        self.assertEqual(value.read_text(),'changed during import')
        self.assertEqual(backup.read_bytes(),previous)

    def test_data_failure(self):
        out=self.root/'private.zip'
        self.run_op('data-export',self.rel,out)
        file=self.src/'data/value'
        file.write_text('newer')
        with patch.object(c.os,'replace',side_effect=OSError('full')),self.assertRaises(OSError):
            self.run_op('data-import',self.rel,out)
        self.assertEqual(file.read_text(),'newer')
        self.idle.side_effect=[None,RuntimeError('busy')]
        with self.assertRaises(RuntimeError):
            self.run_op('data-import',self.rel,out)
        self.assertEqual(file.read_text(),'newer')
        self.idle.side_effect=None
        with zipfile.ZipFile(out,'a') as z:
            z.writestr('data/../../outside','unexpected')
        with self.assertRaises(ValueError):
            self.run_op('data-import',self.rel,out)
        self.assertEqual(file.read_text(),'newer')

    def test_first_import_undo(self):
        archive=self.root/'profile.zip'
        self.run_op('data-export',self.rel,archive)
        data=self.src/'data'
        (data/'value').unlink()
        for sub in (None,'Профили/Пусто'):
            if sub:
                (data/sub).mkdir(parents=True)
            with self.assertRaises(ValueError):
                self.run_op('data-export',self.rel,self.root/'empty.zip')
            self.run_op('data-import',self.rel,archive)
            backup=c.previous_data(self.app,'x4.extension.klipper')
            self.assertIsNotNone(backup)
            with self.assertRaises(ValueError):
                self.run_op('data-import',self.rel,backup)
            self.assertEqual((data/'value').read_text(),'kept')
            self.run_op('data-undo',self.rel)
            self.assertFalse((data/'value').exists())
            if sub:
                self.assertTrue((data/sub).is_dir())
            else:
                self.assertFalse(list(data.iterdir()))
            self.run_op('data-undo',self.rel)
            self.assertEqual((data/'value').read_text(),'kept')
            (data/'value').unlink()

    def test_portable_copy_is_private(self):
        p.write(self.src/'languages/lv.json',{'title':'Mans Klipper'})
        archive=self.root/'portable.zip'
        self.run_op('export',self.rel,archive)
        fresh=self.root/'second'
        build(fresh)
        dest=fresh/c.action(fresh,'install','core/modules/equipment',archive)
        self.assertEqual(p.language(dest,'lv')['title'],'Mans Klipper')
        self.assertNotEqual(p.read(dest/'extension.json')['id'],'x4.extension.klipper')
        self.assertFalse((dest/'data/value').exists())

    def test_backup_crc_and_cache(self):
        info=p.read(self.src/'extension.json')
        root=self.app/'backups'/info['id']
        root.mkdir()
        path=root/'data-before-import.zip'
        with zipfile.ZipFile(path,'w',zipfile.ZIP_STORED) as out:
            out.writestr('x4-data.json',c.json.dumps(dict(format='x4-data-1',id=info['id'],version=info['version'])))
            out.writestr('data/value','profile-A')
        self.assertEqual(c.data_backup_state(self.app,info),'ready')
        hits=c.inspect_data_backup.cache_info().hits
        self.assertEqual(c.data_backup_state(self.app,info),'ready')
        self.assertGreater(c.inspect_data_backup.cache_info().hits,hits)
        corrupt=root/'replacement'
        corrupt.write_bytes(path.read_bytes().replace(b'profile-A',b'profile-B'))
        corrupt.replace(path)
        self.assertEqual(c.data_backup_state(self.app,info),'invalid')
        with self.assertRaises(ValueError):
            self.run_op('data-undo',self.rel)
        self.assertEqual((self.src/'data/value').read_text(),'kept')

    def test_rollback_skips_corrupt_payload(self):
        uid='x4.extension.klipper'
        root=self.app/'backups'/uid
        root.mkdir()
        for name in ('9.zip','10.zip','11.zip'):
            with zipfile.ZipFile(root/name,'w',zipfile.ZIP_STORED) as out:
                for file in c.files(self.src):
                    out.write(file,str(file.relative_to(self.src)))
                out.writestr('assets/content','original-payload')
        self.assertEqual([x['file'] for x in c.backup_list(self.app,uid)],['11.zip','10.zip','9.zip'])
        bad=root/'11.zip'
        bad.write_bytes(bad.read_bytes().replace(b'original-payload',b'modified-payload'))
        self.assertEqual([x['file'] for x in c.backup_list(self.app,uid)],['10.zip','9.zip'])
        with self.assertRaises(ValueError):
            self.run_op('rollback',self.rel,bad.name)
        self.assertTrue(bad.exists())
        self.assertEqual((self.src/'data/value').read_text(),'kept')
        self.run_op('rollback',self.rel,'10.zip')
        self.assertEqual((self.src/'assets/content').read_text(),'original-payload')

    def test_incomplete_rollback_archive(self):
        uid='x4.extension.klipper'
        root=self.app/'backups'/uid
        root.mkdir()
        with zipfile.ZipFile(root/'1.zip','w') as out:
            out.write(self.src/'extension.json','extension.json')
        self.assertEqual(c.backup_list(self.app,uid),[])

    def test_retention_prioritizes_valid_backups(self):
        uid='x4.extension.klipper'
        root=self.app/'backups'/uid
        root.mkdir()
        for name in ('10.zip','20.zip'):
            c.archive(self.src,root/name,True)
        (root/'30.zip').write_bytes(b'broken')
        private=root/'data-before-import.zip'
        private.write_bytes(b'private')
        with patch.object(c.time,'time_ns',return_value=40):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertEqual([x['file'] for x in c.backup_list(self.app,uid)],['40.zip','20.zip','10.zip'])
        self.assertFalse((root/'30.zip').exists())
        self.assertEqual(private.read_bytes(),b'private')

    def test_retention_after_clock_reset(self):
        uid='x4.extension.klipper'
        root=self.app/'backups'/uid
        root.mkdir()
        for name in ('10.zip','20.zip','30.zip'):
            c.archive(self.src,root/name,True)
        (self.src/'data/value').write_text('just before update')
        with patch.object(c.time,'time_ns',return_value=5):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
            with zipfile.ZipFile(root/'5.zip') as archive:
                self.assertEqual(archive.read('data/value'),b'just before update')
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertTrue((root/'6.zip').is_file())
        self.assertEqual(len(c.backup_list(self.app,uid)),3)

    def test_backup_cleanup_retry(self):
        uid='x4.extension.klipper'
        root=self.app/'backups'/uid
        root.mkdir()
        for name in ('10.zip','20.zip','30.zip'):
            c.archive(self.src,root/name,True)
        unlink=Path.unlink
        def fail_one(path,*args,**kwargs):
            if path==root/'10.zip':
                raise PermissionError('busy')
            return unlink(path,*args,**kwargs)
        with patch.object(Path,'unlink',fail_one):
            c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertEqual(len(list(root.glob('*.zip'))),4)
        c.install(self.app,self.zip,self.rel,True,expected=c.checksum(self.zip))
        self.assertEqual(len(list(root.glob('*.zip'))),3)
        self.assertFalse((root/'10.zip').exists())

    def test_module_replaced_while_waiting_for_idle(self):
        manifest=self.app/'core/modules/equipment/module.json'
        old=p.read(manifest)
        def replace_id():
            p.write(manifest,dict(old,id=p.local_id('module')))
        self.idle.side_effect=replace_id
        with self.assertRaises(c.SelectionChanged):
            self.run_op('move',self.rel,'core/modules/equipment')
        self.assertTrue(self.src.is_dir())
        self.idle.side_effect=None
        token=self.run_op('trash',self.rel)
        self.idle.side_effect=replace_id
        with self.assertRaises(c.SelectionChanged):
            self.run_op('restore',token,'core/modules/equipment')
        self.assertTrue((self.app/'trash'/token/'extension/data/value').is_file())
