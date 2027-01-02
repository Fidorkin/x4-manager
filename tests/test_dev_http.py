import json
from pathlib import Path
import tempfile
import sys
import subprocess
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer.package import package
import zipfile


class Web(unittest.TestCase):
    def test_api(self):
        with tempfile.TemporaryDirectory() as work:
            app = Path(work)/'app'
            dist=Path(work)/'dist'
            package(dist)
            with zipfile.ZipFile(next(dist.glob('x4.manager-*.zip'))) as kit:
                kit.extractall(app)
            subprocess.check_call([sys.executable,'-c',r'''
import api_server as server
from card_management import manager_cards as m
from component_controls import controls
import json
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
m.save(m.UNINSTALL_CLIENT,{'address':'127.0.0.1'})
http = server.ThreadingHTTPServer(('127.0.0.1',0),server.ManagerAPIHandler)
Thread(target=http.serve_forever,daemon=True).start()
port = http.server_port
def call(method,path,op='',origin=None,data=b'{}',extra=None):
    con=HTTPConnection('127.0.0.1',port,timeout=5)
    headers={'Origin':origin or 'http://127.0.0.1:'+str(port),'X-X4-Action':op}
    headers.update(extra or {})
    con.request(method,path,body=data if method=='POST' else None,headers=headers)
    r=con.getresponse()
    content=r.read()
    con.close()
    return r.status,content
for path in ('/','/app.js','/app.css','/api/manager-cards','/api/system'):
    st,data=call('GET',path)
    assert st==200,(path,st,data[:90])
st,data=call('GET','/api/manager-size')
assert st==200 and isinstance(json.loads(data)['bytes'],int) and json.loads(data)['bytes']>0,(st,data)
assert call('GET','/api/manager-size?path=/')[0]==400
assert call('POST','/api/components','list','https://invalid.example')[0]==403
route='/api/components'
st,created=call('POST',route,'user-backup-create',data=json.dumps(dict(confirm=True)))
assert st==200,(st,created)
name=json.loads(created)['name']
request=json.dumps(dict(name=name,confirm=True))
assert call('POST',route,'user-backup-download','https://invalid.example',data=request)[0]==403
st,archive=call('POST',route,'user-backup-download',data=request)
assert st==200 and archive[:2]==b'PK'
assert call('POST',route,'user-backup-upload',data=archive)[0]==400
st,uploaded=call('POST',route,'user-backup-upload',data=archive,extra={'X-X4-Confirm':'import-backup'})
assert st==200 and json.loads(uploaded)['name']!=name,(st,uploaded)
assert call('POST',route,'user-backup-plan',data=uploaded)[0]==200
st,data=call('POST','/api/components','list')
assert st==200 and len(json.loads(data)['rows'])==21,(st,len(data))
target=json.dumps({'path':'core/modules/system/klipper','confirm':True})
st,blob=call('POST','/api/components','export',data=target)
assert st==200 and blob[:2]==b'PK'
with patch.object(controls.c,'idle'):
    assert call('POST','/api/components','install',data=blob,extra={'X-X4-Module':b'core/modules/system'.hex()})[0]==200
    assert len(m.sync()['items'])==22
    assert call('POST','/api/components','trash',data=target)[0]==200
    assert len(m.sync()['items'])==21
    token=next((m.STATE.parent/'trash').iterdir()).name
    assert call('POST','/api/components','restore',data=json.dumps({'path':token,'confirm':True}))[0]==200
    assert len(m.sync()['items'])==22
    def op(command,**fields):
        return call('POST','/api/components',command,data=json.dumps(dict(fields,confirm=True)))[0]
    assert op('create-module',path='Tools')==200
    assert op('create-module',path='tools')==409
    def module_id(path):
        rows=json.loads(call('POST','/api/components','list')[1])['rows']
        return next(x['id'] for x in rows if x['path']==path)
    def move_targets():
        rows=json.loads(call('POST','/api/components','list')[1])['rows']
        return next(x['moveTargets'] for x in rows if x.get('id')=='x4.extension.klipper')
    assert 'core/modules/tools' in move_targets() and 'core/modules/system' not in move_targets()
    occupied=controls.APP/'core/modules/tools/KLIPPER'
    occupied.mkdir()
    assert 'core/modules/tools' not in move_targets()
    occupied.rmdir()
    assert op('disable',path='core/modules/tools')==200
    assert 'core/modules/tools' not in move_targets()
    assert op('enable',path='core/modules/tools')==200
    assert 'core/modules/tools' in move_targets()
    dest_id=module_id('core/modules/tools')
    moving=dict(path='core/modules/system/klipper',destination='core/modules/tools',destinationId=dest_id)
    assert op('move',**moving,sourceId='x4.extension.linux')==409
    assert op('move',**moving,sourceId='x4.extension.klipper')==200
    assert 'local-' in m.sync()['items']['system-klipper']['module']
    st,page=call('GET','/')
    assert b'Tools' in page and page.count(b'data-order-id="system-klipper"')==1
    import shutil
    root=controls.APP
    for folder in controls.p.movable_entries(root):
        shutil.rmtree(folder)
    assert json.loads(call('POST','/api/components','list')[1])['factory']
    def archive_for(key):
        dist=root.parent/'dist'
        row=next(row for row in json.loads((dist/'catalog.json').read_text()) if row['id']=='x4.'+key)
        return dist/row['filename']
    def bundled(key,destination):
        archive=archive_for(key)
        return call('POST','/api/components','factory',data=archive.read_bytes(),
                    extra={'X-X4-Module':destination.encode().hex()})[0]
    assert bundled('module.system','modules')==200
    assert op('create-module',path='Мастерская')==200
    assert bundled('extension.klipper','core/modules/мастерская')==200
    assert bundled('extension.klipper','core/modules/system')==409
    assert len(m.sync()['items'])==6
    assert call('GET','/')[1].count(b'data-order-id="system-klipper"')==1
    path='core/modules/мастерская/klipper'
    assert op('trash',path=path)==200
    token=next((root/'trash').iterdir()).name
    def trash_row():
        return next(x for x in json.loads(call('POST','/api/components','list')[1])['rows'] if x['path']==token)
    former_id=module_id('core/modules/мастерская')
    renamed=root/'core/modules/Новый модуль'
    (root/'core/modules/мастерская').rename(renamed)
    assert trash_row()['originalModule']=='core/modules/Новый модуль'
    assert trash_row()['restoreTargets']==['core/modules/system']
    assert op('restore',path=token)==200
    assert (renamed/'klipper/extension.json').is_file()
    assert op('trash',path='core/modules/Новый модуль/klipper')==200
    token=next((root/'trash').iterdir()).name
    (renamed/'klipper').mkdir()
    assert trash_row()['originalOccupied']
    assert op('restore',path=token)==409
    (renamed/'klipper').rmdir()
    assert op('disable',path='core/modules/Новый модуль')==200
    assert trash_row()['originalModule'] is None
    assert op('restore',path=token)==400
    shutil.rmtree(renamed)
    assert op('create-module',path='Мастерская')==200
    assert trash_row()['originalModule'] is None
    assert 'core/modules/мастерская' in trash_row()['restoreTargets']
    (root/'core/modules/system/KLIPPER').mkdir()
    assert 'core/modules/system' not in trash_row()['restoreTargets']
    (root/'core/modules/system/KLIPPER').rmdir()
    assert op('restore',path=token,destination='core/modules/мастерская',destinationId=former_id)==409
    assert (root/'trash'/token/'extension').is_dir()
    assert not (root/'core/modules/мастерская/klipper').exists()
    assert op('restore',path=token,destination='core/modules/system',destinationId=module_id('core/modules/system'))==200
    assert op('trash',path='core/modules/system/klipper')==200
    token=next((root/'trash').iterdir()).name
    assert call('POST','/api/components','discard',data=json.dumps(dict(path=token)))[0]==400
    assert op('discard',path=token)==200
    assert not list((root/'trash').iterdir())
    assert bundled('extension.klipper','core/modules/system')==200
    shutil.copytree(root/'core/modules/system',root/'core/modules/Copy')
    rows=json.loads(call('POST','/api/components','list')[1])['rows']
    assert len([r for r in rows if r['id']=='x4.module.system'])==2
    assert op('detach-module',path='core/modules/Copy')==200
    assert op('detach-module',path='core/modules/Copy')==400
    assert len(m.sync()['items'])==7 and not m.sync()['issues']
    path='core/modules/system/klipper'
    archive=archive_for('extension.klipper')
    c=controls.c
    c.install(root,archive,path,True,expected=c.checksum(archive))
    rows=json.loads(call('POST','/api/components','list')[1])['rows']
    backups=next(x['backups'] for x in rows if x['path']==path)
    assert len(backups)==1 and backups[0]['version']
    bad=root/'backups/x4.extension.klipper/123.zip'
    bad.write_bytes(b'broken')
    rows=json.loads(call('POST','/api/components','list')[1])['rows']
    row=next(x for x in rows if x['path']==path)
    assert row['skippedBackups']==1 and row['backups']==backups
    assert op('rollback',path=path,destination=bad.name)==400
    assert bad.read_bytes()==b'broken'
    bad.unlink()
    assert op('rollback',path=path,destination='../file')==400
    assert op('rollback',path=path,destination=backups[0]['file'])==200
    file=root/path/'data/user.json'
    file.write_text('first')
    st,blob=call('POST','/api/components','data-export',data=json.dumps(dict(path=path)))
    assert st==200 and blob[:2]==b'PK'
    file.write_text('second')
    headers={'X-X4-Module':path.encode().hex()}
    assert call('POST','/api/components','data-import',data=blob,extra=headers)[0]==400
    assert file.read_text()=='second'
    headers['X-X4-Confirm']='replace-data'
    assert call('POST','/api/components','data-import',data=blob,extra=headers)[0]==200
    assert file.read_text()=='first'
    rows=json.loads(call('POST','/api/components','list')[1])['rows']
    def data_row():
        return next(x for x in json.loads(call('POST','/api/components','list')[1])['rows'] if x['path']==path)
    assert data_row()['previousDataState']=='ready'
    backup=c.previous_data(root,data_row()['id'])
    saved=backup.read_bytes()
    manifest=root/path/'extension.json'
    original=manifest.read_bytes()
    manifest.write_text(json.dumps(dict(json.loads(original),version='0.99.0')))
    assert data_row()['previousDataState']=='incompatible' and not data_row()['previousData']
    assert op('data-undo',path=path)==400
    assert backup.read_bytes()==saved and file.read_text()=='first'
    manifest.write_bytes(original)
    assert data_row()['previousData']
    backup.write_bytes(b'broken')
    assert data_row()['previousDataState']=='invalid' and not data_row()['previousData']
    assert op('data-undo',path=path)==400 and file.read_text()=='first'
    backup.write_bytes(saved)
    assert data_row()['previousData']
    assert op('data-undo',path=path)==200
    assert file.read_text()=='second'
    file.unlink()
    assert call('POST','/api/components','data-import',data=blob,extra=headers)[0]==200
    assert data_row()['previousDataState']=='empty'
    assert file.read_text()=='first'
    assert op('data-undo',path=path)==200
    assert not file.exists()
    assert data_row()['previousDataState']=='ready'
    assert op('data-undo',path=path)==200
    assert file.read_text()=='first'
    # Make the local copy depend on Klipper and add one indirect dependency.
    dep=root/'core/modules/Copy/klipper/extension.json'
    data=json.loads(dep.read_text())
    data['requires']=['x4.extension.klipper']
    dep.write_text(json.dumps(data))
    def preview(path):
        status,body=call('POST','/api/components','impact',data=json.dumps(dict(path=path)))
        assert status==200
        return json.loads(body)
    old=preview(path)
    assert [r['path'] for r in old['affected']]==['core/modules/Copy/klipper']
    assert op('disable',path=path)==409
    assert op('trash',path=path)==409
    assert op('purge',path=path)==409
    assert (root/path).exists()
    extra=root/'core/modules/мастерская/Датчик'
    controls.p.init(extra,'extension')
    info=controls.p.read(extra/'extension.json')
    info['requires']=[data['id']]
    controls.p.write(extra/'extension.json',info)
    untouched=root/'core/modules/Untouched'
    untouched.mkdir()
    new=preview(path)
    assert not list(untouched.iterdir())
    assert len(new['affected'])==2
    assert op('disable',path=path,impact=old['token'])==409
    assert not json.loads((root/path/'extension.json').read_text()).get('disabled')
    mod=preview('core/modules/system')
    assert [r['path'] for r in mod['affected'] if r['inside']]==[path]
    assert len(mod['affected'])==3
    assert op('disable',path='core/modules/system',impact=mod['token'])==200
    rows=json.loads(call('POST','/api/components','list')[1])['rows']
    assert next(x['parentUnavailable'] for x in rows if x['path']==path)
    assert next(x['missing'] for x in rows if x['path']=='core/modules/Copy/klipper')==['x4.extension.klipper']
    assert next(x['missing'] for x in rows if x['path']=='core/modules/мастерская/Датчик')==[data['id']]
    assert op('enable',path='core/modules/system')==200
    assert len(m.sync()['items'])==8
    assert op('trash',path=path,impact=preview(path)['token'])==200
    assert len(m.sync()['items'])==5
    token=next((root/'trash').iterdir()).name
    assert op('restore',path=token)==200
    assert len(m.sync()['items'])==8
    file=root/path/'card.html'
    original=file.read_bytes()
    file.write_text('modified private content')
    st,response=call('POST','/api/components','list')
    assert st==200 and b'modified private content' not in response
    report=json.loads(response)
    assert report['problems']==[dict(path=path+'/card.html',reason='badRenderer')],report['problems']
    assert next(x['missing'] for x in report['rows'] if x['path']=='core/modules/Copy/klipper')==['x4.extension.klipper']
    assert preview(path)['affected']==[]
    file.write_bytes(original)
    assert json.loads(call('POST','/api/components','list')[1])['problems']==[]
http.shutdown()
http.server_close()
'''],cwd=str(app/'core'))
