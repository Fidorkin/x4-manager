"""Local API adapter. The installer logic never runs inside the Manager HTTP service."""
import json
import os
from pathlib import Path
import stat
import subprocess
from urllib.parse import urlsplit

from runtime_paths import ROOT
from update_recovery.online_print_state import print_state
from installer.verification.helper_identity import matches, catalog_matches
from installer.verification import manifest as m
from installer.verification.local_inventory import Inventory, read_json, safe_path
from installer.verification.maintenance_inventory import report as maintenance_report, installed, PROTECTED
from installer.update.selection import select
from installer.state.operation_state import State, atomic_json, exclusive, timestamp
from installer.migration.overrides import Overrides, FACTORY, RECEIPT, factory_path

HELPER='/usr/local/sbin/x4-manager-maintenance'
UNIT='x4-manager-online-update.service'
ACTIONS={'check','verify','update','repair','recover'}
WRITE={'update','repair','recover'}
MAX_STATE=4*1024*1024
MAX_LOG=1024*1024


def safe(root,relative):
    path=root/relative
    if root.resolve()!=root or path.resolve()!=path:raise ValueError('unsafe_state_path')
    for parent in (path,*path.parents):
        if parent==root:break
        if parent.is_symlink():raise ValueError('unsafe_state_path')
    return path


def read(path,limit):
    with path.open('rb') as f:raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError('state_too_large')
    return raw


def regular(path):
    try:return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:return False


def online(root):
    try:
        folder=safe(root,'installer');flag=safe(root,'installer/.server-mode')
        if not folder.is_dir():return False
        return not flag.exists() or regular(flag) and read(flag,64).decode().strip()=='online'
    except (OSError,ValueError,UnicodeError):return False


def worker_state(run=subprocess.run):
    try:
        result=run(['/bin/systemctl','show',UNIT,'--all','-p','ActiveState','-p','Result'],
                   check=False,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=3)
        info=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
        state=info.get('ActiveState')
        if state in ('active','activating','reloading','deactivating'):return True,info.get('Result')
        if state in ('inactive','failed'):return False,info.get('Result')
    except (OSError,subprocess.SubprocessError,ValueError):pass
    return None,None


def available(action='check',run=subprocess.run):
    try:
        f=Path(HELPER);info=f.lstat()
        if f.resolve()!=f or not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:return False
        if action not in ACTIONS:return False
        return run(['/usr/bin/sudo','-n','-l',HELPER,'online-run-'+action],cwd='/',
                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=3).returncode==0
    except (OSError,subprocess.SubprocessError):return False


def helper_upgrade_required(root):
    if not matches(root/'uninstaller/cleanup.py'):
        return True
    cached=safe(root,'data/installer/catalog.json')
    if regular(cached):
        try:return not catalog_matches(json.loads(read(cached,MAX_STATE)))
        except (OSError,ValueError,TypeError,AttributeError):pass
    return False


def status(root=ROOT,probe=available,busy=worker_state,printer=print_state):
    path=safe(root,'data/installer/status.json')
    value=json.loads(read(path,MAX_STATE)) if regular(path) else {'last_check':None,'components':[],'operation':None}
    if not isinstance(value,dict):raise ValueError('invalid_status')
    value=dict(value)
    try:
        info=json.loads(read(safe(root,'installer/build_info.json'),MAX_STATE))
        value['installed_release']=info.get('installer_version')
    except (OSError,ValueError,TypeError,AttributeError):value['installed_release']=None
    running,result=busy();state=printer();mode=online(root)
    journal=root/'.x4-switch.json'
    pending=journal.exists() or journal.is_symlink()
    helper=probe()
    cached=safe(root,'data/installer/catalog.json')
    upgrade_required=bool(helper and helper_upgrade_required(root))
    op=value.get('operation')
    # A worker killed externally cannot keep displaying a stale running state.
    if running is False and isinstance(op,dict) and op.get('phase') not in ('completed','up_to_date','failed','blocked','rolled_back','recovered_files'):
        value['operation']=dict(op,phase='interrupted',error='operation_interrupted')
    if (root/'app').is_dir():
        try:
            catalog=m.parse(read(cached,MAX_STATE)) if regular(cached) else None
            metadata=maintenance_report(root,catalog,verify=False,online=mode)
            known={r['id']:r for r in value.get('components',[]) if isinstance(r,dict) and 'id' in r}
            for row in metadata:
                prior=known.get(row['id'])
                if prior and row['enabled'] and prior.get('enabled',True) and row['installed']==prior.get('installed') and row['state']!='development':
                    row['state']=prior['state'];row['integrity']=prior.get('integrity')
                    row['available']=prior.get('available') if mode else None
                    if not mode and row['state']=='update':row['state']='unchecked'
            value['components']=metadata
        except (OSError,ValueError,TypeError,KeyError):pass
    selected_available=installed(root)[0] is not None
    local_helper_ok=bool(helper and matches(root/'uninstaller/cleanup.py'))
    value.update(server_online=bool(mode),printer_state=state,busy=running,worker_result=result,
                 helper_available=helper,helper_upgrade_required=upgrade_required,pending_recovery=pending,
                 can_check=bool(helper and mode and running is False and not pending),
                 can_verify=bool(helper and running is False and not pending and regular(cached)),
                 can_apply=bool(local_helper_ok and selected_available and mode and running is False and not pending and state=='idle'),
                 can_toggle=bool(selected_available and running is False and not pending and state=='idle'),
                 toggle_block_reason=('installed_receipt_required' if not selected_available else
                                      'pending_switch_recovery_required' if pending else
                                      'printer_busy' if state!='idle' else
                                      'installer_busy_or_unknown' if running is not False else None),
                 can_recover=bool(helper and running is False and pending and state=='idle'))
    return value


def logs(root=ROOT):
    entries=[]
    for name in ('operations.previous.jsonl','operations.jsonl'):
        file=safe(root,'data/installer/'+name)
        if not regular(file):continue
        for line in read(file,MAX_LOG).splitlines()[-200:]:
            try:
                row=json.loads(line)
                if isinstance(row,dict):entries.append(row)
            except (ValueError,UnicodeError):continue
    return entries[-200:]


def clear_logs(root):
    # Only the display log. Keep operation status, recovery journal and user backups.
    with exclusive(root):
        state=State(root)
        old=safe(state.folder,'operations.previous.jsonl')
        if old.exists():old.unlink()
        entry=dict(operation='clear-logs',phase='log_cleared',at=timestamp())
        atomic_bytes(state.journal,(json.dumps(entry,ensure_ascii=False)+'\n').encode())


def same_origin(handler):
    local,port=handler.connection.getsockname()[:2]
    host='{}:{}'.format(local,port)
    if handler.headers.get('Host')!=host or handler.headers.get('Origin')!='http://'+host:
        raise PermissionError('direct_address_required')


def start(handler,authorized,root=ROOT,probe=available,busy=worker_state,printer=print_state,run=subprocess.run,upgrade_required=helper_upgrade_required):
    try:
        same_origin(handler)
        action=handler.headers.get('X-X4-Action','')
        length=int(handler.headers.get('Content-Length','0'))
        if action not in ACTIONS|{'selection','toggle','clear-logs'} or not 0<length<=32768:raise ValueError('invalid_request')
        body=json.loads(handler.rfile.read(length))
        if action=='clear-logs':
            authorized(handler)
            if body!={'confirm':True} or body['confirm'] is not True:raise ValueError('confirmation_required')
            if busy()[0] is not False:return handler._send_json(409,{'error':'installer_busy_or_unknown'})
            clear_logs(root)
            return handler._send_json(200,{'ok':True})
        if action in ('selection','toggle'):
            authorized(handler)
            if printer()!='idle' or busy()[0] is not False:return handler._send_json(409,{'error':'printer_busy_or_installer_busy'})
            if (root/'.x4-switch.json').exists():return handler._send_json(409,{'error':'pending_switch_recovery_required'})
            if action=='toggle':
                if set(body)!={'id','enabled','confirm'} or type(body['enabled']) is not bool or body['confirm'] is not True:raise ValueError('invalid_request')
                toggle(root,body['id'],body['enabled'],printer)
                return handler._send_json(200,{'ok':True})
            if set(body)!={'ids'}:raise ValueError('invalid_request')
            if not online(root):return handler._send_json(409,{'error':'server_offline'})
            cached=m.parse(read(safe(root,'data/installer/catalog.json'),MAX_STATE))
            order,_,_=select(root,cached,body['ids'])
            return handler._send_json(200,{'ids':order,'release':cached['release']})
        if action in WRITE:
            authorized(handler)
            if body.get('confirm') is not True:raise ValueError('confirmation_required')
            if action=='recover':
                if set(body)!={'confirm'}:raise ValueError('invalid_request')
            elif set(body)!={'confirm','ids','confirmed','release'}:
                if printer()!='idle':return handler._send_json(409,{'error':'printer_busy'})
                raise ValueError('selection_required')
        elif body!={}:raise ValueError('invalid_request')
        if action in ('check','update','repair') and not online(root):return handler._send_json(409,{'error':'server_offline'})
        journal=root/'.x4-switch.json'
        pending=journal.exists() or journal.is_symlink()
        if pending!=(action=='recover'):return handler._send_json(409,{'error':'pending_switch_recovery_required' if pending else 'no_pending_switch'})
        if action in WRITE and printer()!='idle':return handler._send_json(409,{'error':'printer_busy'})
        running,_=busy()
        if running is not False:return handler._send_json(409,{'error':'installer_busy_or_unknown'})
        if not probe(action):return handler._send_json(503,{'error':'installer_helper_unavailable'})
        pending_request=None
        if action in ('update','repair'):
            cached=m.parse(read(safe(root,'data/installer/catalog.json'),MAX_STATE))
            order,_,_=select(root,cached,body['ids'])
            if body.get('release')!=cached['release'] or not isinstance(body['confirmed'],list) or set(order)!=set(body['confirmed']):return handler._send_json(409,{'error':'selection_changed'})
            if 'x4.uninstaller' in order and upgrade_required(root):return handler._send_json(409,{'error':'helper_upgrade_requires_putty'})
            pending_request=safe(root,'data/installer/selection.json')
            fd=os.open(str(pending_request),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'w') as stream:
                json.dump({'ids':body['ids'],'confirmed':order,'release':cached['release']},stream);stream.flush();os.fsync(stream.fileno())
        try:
            result=run(['/usr/bin/sudo','-n',HELPER,'online-run-'+action],cwd='/',stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=22)
        except BaseException:
            if pending_request and pending_request.exists():pending_request.unlink()
            raise
        if result.returncode:
            if pending_request and pending_request.exists():pending_request.unlink()
            return handler._send_json(409,{'error':'installer_start_rejected'})
        return handler._send_json(202,{'accepted':True,'operation':action})
    except PermissionError:return handler._send_json(403,{'error':'not_authorized'})
    except (ValueError,TypeError,AttributeError,KeyError) as error:return handler._send_json(400,{'error':str(error) if str(error).replace('_','').isalnum() and len(str(error))<80 else 'invalid_request'})
    except BlockingIOError:return handler._send_json(409,{'error':'installer_busy_or_unknown'})
    except (OSError,subprocess.SubprocessError):return handler._send_json(503,{'error':'installer_unavailable'})


def atomic_bytes(path,data):
    import tempfile
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=str(path.parent),delete=False) as out:
            temp=Path(out.name);out.write(data);out.flush();os.fsync(out.fileno())
        os.replace(str(temp),str(path))
    finally:
        if temp is not None and temp.exists():temp.unlink()


def toggle(root,uid,enabled,printer):
    if not isinstance(uid,str) or not m.ID.fullmatch(uid) or uid in PROTECTED or not uid.startswith(('x4.module.','x4.extension.')):
        raise ValueError('invalid_component')
    with exclusive(root):
        # A worker may have left a switch journal between the HTTP precheck
        # and acquisition of this lock. Never mutate the old or staged tree.
        journal=root/'.x4-switch.json'
        if journal.exists() or journal.is_symlink():raise ValueError('pending_switch_recovery_required')
        if printer()!='idle':raise ValueError('printer_busy')
        _,rows=installed(root);row=rows.get(uid)
        inv=Inventory(root);folder=inv.paths.get(uid)
        if not row or not folder:raise ValueError('component_unavailable')
        kind=uid.split('.')[1];name=kind+'.json';path=safe_path(folder,name)
        info=read_json(path)
        if info.get('development') is True:raise ValueError('component_unavailable')
        cached=safe(root,'data/installer/catalog.json')
        if regular(cached) and uid not in m.validate(m.parse(read(cached,MAX_STATE))):
            raise ValueError('component_unavailable')
        if info.get('disabled',False)==(not enabled):return
        original=None
        if enabled:
            base=inv.source(row,name)
            if base is not None:original=base.read_bytes()
            else:
                # Older Manager versions wrote the disabled flag without a factory
                # receipt. Recover ONLY exact bytes matching the installed catalog.
                legacy=dict(info);legacy.pop('disabled',None)
                for flag in (legacy,dict(legacy,disabled=False)):
                    for ending in ('','\n'):
                        candidate=(json.dumps(flag,ensure_ascii=False,indent=2)+ending).encode()
                        if m.digest(candidate)==row['files'].get(name):original=candidate;break
                    if original is not None:break
            if original is None:raise ValueError('component_damaged')
            for filename in row['files']:
                if filename!=name and inv.source(row,filename) is None:raise ValueError('component_damaged')
            if kind=='extension':
                module=read_json(safe_path(folder.parent,'module.json'))
                if module.get('disabled'):raise ValueError('parent_disabled')
            for dep,version in row['requires'].items():
                parent=inv.paths.get(dep)
                if inv.versions.get(dep)!=version or parent and dep not in PROTECTED and read_json(safe_path(parent,dep.split('.')[1]+'.json')).get('disabled') is True:raise ValueError('dependency_unavailable')
        overrides_path=safe_path(root,'app/'+RECEIPT)
        try:entries=read_json(overrides_path)
        except (OSError,ValueError):entries={}
        if not isinstance(entries,dict):raise ValueError('invalid_override_receipt')
        current=path.read_bytes()
        factory=safe_path(root,'app/'+FACTORY+'/'+uid+'/'+name)
        key=uid+'/'+name
        if printer()!='idle':raise ValueError('printer_busy')
        if enabled:
            # Exact verified factory metadata already has the desired enabled state.
            if json.loads(original).get('disabled'):raise ValueError('component_damaged')
            atomic_bytes(path,original)
            entries.pop(key,None)
            atomic_json(overrides_path,entries)
            if factory.is_file():factory.unlink()
        else:
            if m.digest(current)==row['files'].get(name):
                factory.parent.mkdir(parents=True,exist_ok=True)
                if factory.exists():factory.unlink()
                with factory.open('xb') as stream:stream.write(current)
                info['disabled']=True
                data=(json.dumps(info,ensure_ascii=False,indent=2)+'\n').encode()
                entries[key]={'factory':m.digest(current),'local':m.digest(data)}
                atomic_json(overrides_path,entries)
                atomic_bytes(path,data)
            else:
                # A damaged component may be disabled, but cannot be re-enabled until repaired.
                info['disabled']=True;atomic_json(path,info)

def get(handler):
    try:
        path=urlsplit(handler.path)
        if path.query:return handler._send_json(400,{'error':'invalid_query'})
        if path.path=='/api/installer/status':
            value=status()
            try:
                local,port=handler.connection.getsockname()[:2]
                allowed=json.loads(read(safe(ROOT,'uninstaller/.uninstall-client'),1024))['address']
                authorized=handler.headers.get('Host')=='{}:{}'.format(local,port) and handler.client_address[0]==allowed
            except (OSError,ValueError,KeyError,TypeError):authorized=False
            if not authorized:value.update(can_apply=False,can_recover=False,can_toggle=False,toggle_block_reason='not_authorized')
            value['can_clear_logs']=bool(authorized and value['busy'] is False)
            return handler._send_json(200,value)
        if path.path=='/api/installer/logs':return handler._send_json(200,{'entries':logs()})
        return handler._send_json(404,{'error':'not_found'})
    except (OSError,ValueError,TypeError):return handler._send_json(503,{'error':'installer_state_unavailable'})
