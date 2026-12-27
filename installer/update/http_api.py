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
    value.update(server_online=bool(mode),printer_state=state,busy=running,worker_result=result,
                 helper_available=helper,helper_upgrade_required=upgrade_required,pending_recovery=pending,
                 can_check=bool(helper and mode and running is False and not pending),
                 can_verify=bool(helper and running is False and not pending and regular(cached)),
                 can_apply=bool(helper and not upgrade_required and mode and running is False and not pending and state=='idle'),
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
        if action not in ACTIONS or not 0<length<=64:raise ValueError('invalid_request')
        body=json.loads(handler.rfile.read(length))
        if action in WRITE:
            authorized(handler)
            if body!={'confirm':True} or type(body.get('confirm')) is not bool:raise ValueError('confirmation_required')
        elif body!={}:raise ValueError('invalid_request')
        if action in ('check','update','repair') and not online(root):return handler._send_json(409,{'error':'server_offline'})
        journal=root/'.x4-switch.json'
        pending=journal.exists() or journal.is_symlink()
        if pending!=(action=='recover'):return handler._send_json(409,{'error':'pending_switch_recovery_required' if pending else 'no_pending_switch'})
        if action in WRITE and printer()!='idle':return handler._send_json(409,{'error':'printer_busy'})
        running,_=busy()
        if running is not False:return handler._send_json(409,{'error':'installer_busy_or_unknown'})
        if not probe(action):return handler._send_json(503,{'error':'installer_helper_unavailable'})
        if action in ('update','repair') and upgrade_required(root):return handler._send_json(409,{'error':'helper_upgrade_requires_putty'})
        result=run(['/usr/bin/sudo','-n',HELPER,'online-run-'+action],cwd='/',stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=22)
        if result.returncode:return handler._send_json(409,{'error':'installer_start_rejected'})
        return handler._send_json(202,{'accepted':True,'operation':action})
    except PermissionError:return handler._send_json(403,{'error':'not_authorized'})
    except (ValueError,TypeError,AttributeError):return handler._send_json(400,{'error':'invalid_request'})
    except (OSError,subprocess.SubprocessError):return handler._send_json(503,{'error':'installer_unavailable'})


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
            if not authorized:value.update(can_apply=False,can_recover=False)
            return handler._send_json(200,value)
        if path.path=='/api/installer/logs':return handler._send_json(200,{'entries':logs()})
        return handler._send_json(404,{'error':'not_found'})
    except (OSError,ValueError,TypeError):return handler._send_json(503,{'error':'installer_state_unavailable'})
