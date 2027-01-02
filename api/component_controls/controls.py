"""Management endpoints, restricted to the installation client and same origin."""
import fcntl
import hashlib
import json
import shutil
import zipfile
from pathlib import Path
import re
import sys
import time
import tempfile
import portable as p

from runtime_paths import APP, UPDATER
sys.path.insert(0,str(UPDATER))
import components as c
import catalog
from backup_operations import user_backups, klipper_actions
from emmc import emmc_actions
from rdp import rdp_actions
from operations import operation_progress
import http.client


def active(app,**options):
    from card_management.manager_cards import BUILTIN_HASHES
    return p.snapshot(app,BUILTIN_HASHES,initialize=False,**options)


def impact(app,relative):
    folder,kind,info=c.folder_for(app,relative)
    paths={}
    _,before,_,_=active(app,locations=paths)
    _,after,_,_=active(app,exclude=folder)
    affected=[]
    for key in sorted(before.keys()-after.keys()):
        item=before[key]
        path=paths[item['permanent_id']]
        if path!=folder:
            affected.append(dict(path=str(path.relative_to(app)),id=item['permanent_id'],
                                 inside=kind=='module' and path.parent==folder))
    state=[relative,info['id'],info['version'],affected]
    token=hashlib.sha256(json.dumps(state,sort_keys=True).encode()).hexdigest()
    return dict(affected=affected,token=token)


def inventory(app,problems=None):
    paths={}
    modules,items,_,_=active(app,locations=paths,problems=problems)
    available={m['id'] for m in modules.values()}|{item['permanent_id'] for item in items.values()}
    rows = []
    home=p.fixed_page(app,'home')
    parents = [home]
    for path in sorted(p.movable_entries(app)):
        if path.name.startswith('.') or path.is_symlink() or not path.is_dir():
            continue
        parents.append(path)
    for folder in parents:
        try:
            children=sorted(folder.iterdir())
        except OSError:
            continue
        for path in [folder]+children:
            if path==home or not path.is_dir() or path.is_symlink() or path.name.startswith('.'):
                continue
            try:
                rel=str(path.relative_to(app))
                _,kind,info=c.folder_for(app,rel)
                requires=info.get('requires',[])
                missing=[x for x in requires if isinstance(x,str) and x not in available] if isinstance(requires,list) else []
                state=c.data_backup_state(app,info) if kind=='extension' else 'none'
                backups,skipped=c.backup_inventory(app,info['id']) if kind=='extension' else ([],0)
                rows.append(dict(path=rel,kind=kind,id=info['id'],disabled=bool(info.get('disabled')),
                                 pinned=p.pinned_name(path.name),
                                 active=info['id'] in available and paths.get(info['id'])==path,
                                 missing=missing,parentUnavailable=kind=='extension' and folder not in paths.values(),
                                 previousData=state in ('ready','empty'),previousDataState=state,
                                 backups=backups,skippedBackups=skipped))
            except p.ERRORS:
                continue
    targets={}
    for module in modules.values():
        if module['id']=='x4.module.settings':
            continue
        parent=paths[module['id']]
        if parent!=home and parent not in parents:
            continue
        try:
            targets[module['id']]=(str(parent.relative_to(app)),{f.name.casefold() for f in parent.iterdir()})
        except OSError:
            continue
    for row in rows:
        if row['kind']=='extension' and not row['pinned']:
            current=Path(row['path'])
            row['moveTargets']=[path for path,names in targets.values()
                                if path!=str(home.relative_to(app)) and path!=str(current.parent)
                                and current.name.casefold() not in names]
    for folder in sorted(p.storage(app,'trash').iterdir()):
        if folder.is_symlink() or not re.fullmatch('[a-f0-9]{32}',folder.name):
            continue
        try:
            receipt=p.read(folder/'receipt.json')
            original_name=Path(receipt['path']).name
            name=original_name.casefold()
            original=receipt['module']
            original_path,occupied=targets.get(original,(None,set()))
            alternatives=[path for uid,(path,names) in targets.items()
                          if not p.pinned_name(original_name) and uid!=original and path!=str(home.relative_to(app)) and name not in names]
            rows.append(dict(kind='trash',path=folder.name,id=receipt['path'],expires=receipt['deleted']+c.WEEK,
                             pinned=p.pinned_name(original_name),
                             originalModule=original_path,originalOccupied=name in occupied,
                             restoreTargets=alternatives))
        except p.ERRORS:
            continue
    return rows


def handle(handler,guard,lock):
    try:
        guard(handler)
        p.require_no_user_restore(APP)
        command = handler.headers.get('X-X4-Action','')
        length = int(handler.headers.get('Content-Length','0'))
        if command in ('rdp-check','rdp-repair','rdp-install','rdp-remove','rdp-repositories'):
            from card_management.manager_cards import STATE
            if not 0 < length <= 128:
                raise ValueError('Invalid request')
            body=json.loads(handler.rfile.read(length))
            repair=command!='rdp-check'
            if (not isinstance(body,dict) or
                    (set(body)!={'confirm'} or body['confirm'] is not True if repair else bool(body))):
                raise ValueError('Invalid request')
            with lock, (p.storage(APP,'temp')/'.lock').open('a') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX)
                p.require_no_user_restore(APP)
                if ('system-rdp' not in active(APP)[1]
                        or 'system-rdp' not in p.read(STATE)['catalog']):
                    raise ValueError('RDP extension unavailable')
                if handler.headers.get("Accept")==operation_progress.MIME:
                    return operation_progress.respond(handler,lambda progress: rdp_actions.handle(APP,command,progress))
                result = rdp_actions.handle(APP,command)
            return handler._send_json(200, result)
        if command in emmc_actions.ACTIONS:
            if not 0<length<=8192:
                raise ValueError('Invalid request')
            body=json.loads(handler.rfile.read(length))
            with lock, (p.storage(APP,'temp')/'.lock').open('a') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX)
                p.require_no_user_restore(APP)
                result=emmc_actions.handle(APP,command,body)
            return handler._send_json(200,result)
        if command in klipper_actions.ACTIONS:
            if "macros-klipper-config-backup" not in active(APP)[1]:
                raise ValueError("Klipper backup extension unavailable")
            return klipper_actions.handle(handler,APP,command,length,lock)
        if command in user_backups.ACTIONS:
            return user_backups.handle(handler,APP,command,length,lock)
        if command in ('release-mode-status','release-mode','release-list','release-apply'):
            if not 0<length<=4096:
                raise ValueError('Invalid request')
            body=json.loads(handler.rfile.read(length))
            if not isinstance(body,dict):
                raise ValueError('Invalid request')
            if command=='release-mode-status':
                if body:raise ValueError('Invalid request')
                result={'mode':catalog.settings(APP)}
            elif command=='release-list':
                result=catalog.listing(APP)
            elif body.get('confirm') is not True:
                raise ValueError('Confirmation required')
            elif command=='release-mode':
                result=catalog.choose(APP,body.get('mode'),lock)
            else:
                if handler.headers.get("Accept")==operation_progress.MIME:
                    def update(progress):
                        try:
                            return catalog.update(APP,body,lock,progress=progress)
                        except catalog.CatalogError as error:
                            return {'error':str(error)}
                        except c.SelectionChanged:
                            return {'error':'selection_changed'}
                        except http.client.HTTPException:
                            return {'error':'catalog_unavailable'}
                        except FileExistsError:
                            return {'error':'name_occupied'}
                        except (RuntimeError,ConnectionError,TimeoutError,KeyError):
                            return {'error':'printer_or_component_unavailable'}
                        except PermissionError:
                            return {'error':'installation_client_only'}
                        except p.ERRORS+(zipfile.BadZipFile,c.zlib.error,EOFError):
                            return {'error':'invalid_component'}
                    return operation_progress.respond(handler,update)
                result=catalog.update(APP,body,lock)
            return handler._send_json(200,result)
        if command not in ('list','impact','factory','create-module','move','disable','enable','detach','detach-module','trash','restore','discard','purge','rollback','export','data-export','data-import','data-undo','install') or not 0<length<=c.LIMIT:
            raise ValueError('Invalid request')
        with lock, (p.storage(APP,'temp')/'.lock').open('a') as fd:
            fcntl.flock(fd,fcntl.LOCK_EX)
            p.require_no_user_restore(APP)
            if command in ('install','factory','data-import'):
                if command=='data-import' and handler.headers.get('X-X4-Confirm')!='replace-data':
                    raise ValueError('Confirmation required')
                with tempfile.TemporaryDirectory(dir=str(p.storage(APP,'temp'))) as tmp:
                    src=Path(tmp)/'import.zip'
                    c.space(APP,length)
                    with src.open('wb') as stream:
                        while length:
                            block=handler.rfile.read(min(length,65536))
                            if not block:
                                raise ValueError('Short upload')
                            stream.write(block)
                            length-=len(block)
                    dest=bytes.fromhex(handler.headers['X-X4-Module']).decode()
                    if command=='factory':
                        c.action(APP,command,dest,src,selection=handler.headers.get('X-X4-Destination-Id'))
                    else:
                        c.action(APP,command,dest,src)
            else:
                if length>4096:
                    raise ValueError('Invalid request')
                body=json.loads(handler.rfile.read(length))
                if not isinstance(body,dict):
                    raise ValueError('Invalid request')
                name=body.get('path','')
                if command=='impact':
                    return handler._send_json(200,impact(APP,name))
                if command=='list':
                    problems=[]
                    return handler._send_json(200,dict(rows=inventory(APP,problems),problems=problems,mode=catalog.settings(APP),factory=p.release_file(APP,'factory.json').is_file()))
                if command in ('export','data-export'):
                    with tempfile.TemporaryDirectory(dir=str(p.storage(APP,'temp'))) as tmp:
                        target=Path(tmp)/'export.zip'
                        c.action(APP,command,name,target)
                        handler.send_response(200)
                        handler.send_header('Content-Type','application/zip')
                        handler.send_header('Content-Disposition','attachment; filename="extension.zip"')
                        handler.send_header('Content-Length',str(target.stat().st_size))
                        handler.send_header('Cache-Control','no-store')
                        handler.end_headers()
                        with target.open('rb') as src:
                            shutil.copyfileobj(src,handler.wfile)
                        return
                if body.get('confirm') is not True:
                    raise ValueError('Confirmation required')
                selection=None
                if command in ('move','restore') and body.get('destination') is not None:
                    if not isinstance(body['destination'],str):
                        raise ValueError('Invalid destination')
                    selection=(body.get('sourceId'),body.get('destinationId'))
                if command in ('disable','trash','purge'):
                    preview=impact(APP,name)
                    if (preview['affected'] or 'impact' in body) and body.get('impact')!=preview['token']:
                        return handler._send_json(409,dict(error='impact_changed',**preview))
                c.action(APP,command,name,body.get("destination") if command in ("move","restore","rollback") else None,selection=selection)
        handler._send_json(200,{'ok':True})
    except c.SelectionChanged:
        handler._send_json(409,{'error':'selection_changed'})
    except catalog.CatalogError as err:
        handler._send_json(409,{'error':str(err)})
    except http.client.HTTPException:
        handler._send_json(503,{'error':'catalog_unavailable'})
    except FileExistsError:
        handler._send_json(409,{'error':'name_occupied'})
    except PermissionError:
        handler._send_json(403,{'error':'installation_client_only'})
    except (RuntimeError,ConnectionError,TimeoutError,KeyError) as err:
        handler._send_json(409,{'error':'printer_or_component_unavailable'})
    except p.ERRORS+(zipfile.BadZipFile,c.zlib.error,EOFError):
        handler._send_json(400,{'error':'invalid_component'})


def maintenance():
    while True:
        try:
            with (p.storage(APP,'temp')/'.lock').open('a') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX)
                if not p.user_restore_pending(APP):
                    c.tidy(APP,time.time())
        except p.ERRORS:
            pass
        time.sleep(3600)

