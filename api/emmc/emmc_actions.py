"""Authenticated local API for cleanup inventory and confirmed operations."""
from datetime import datetime, timezone
import json
import os
import stat
import subprocess

from emmc_catalog import refresh, verify, LIMIT, PolicyError
from emmc.cleanup.emmc_cleanup import scan, debian_version
from emmc.cleanup.emmc_executor import validate_selection
from emmc.policy.emmc_trust import TRUSTED_KEYS
from printer_profiles import printer_selection
from emmc import emmc_diagnostics, emmc_capacity
from emmc.diagnostics import storage_health
from emmc.cleanup import apt_cache_policy
import portable as p

ACTIONS = ('emmc-catalog-sync','emmc-check', 'emmc-delete', 'emmc-diagnose', 'emmc-expansion-check', 'emmc-expand', 'emmc-cache-policy')
HELPER = '/usr/local/sbin/x4-manager-maintenance'


def context(app):
    version=debian_version()
    state=printer_selection.state(app)
    model=(state['selected']['model'] if state['status']=='match'
           and state['selected']['manufacturer']=='artillery' else None)
    if not version or not model:
        return None, None, None, 'printer_or_os_unknown'
    if not TRUSTED_KEYS:
        return version, model, None, 'unconfigured'
    try:
        policy,status=refresh(app,TRUSTED_KEYS)
    except (OSError,ValueError):
        return version,model,None,'invalid_catalog'
    return version,model,policy,status


def maintenance_available(action='emmc-cleanup'):
    if action not in ('emmc-cleanup','emmc-policy-check','emmc-expansion-check','emmc-expand','emmc-health','emmc-cache-policy'):
        return False
    try:
        info=os.lstat(HELPER)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
            return False
        result=subprocess.run(['/usr/bin/sudo','-n','-l',HELPER,action],
                              cwd='/',stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,timeout=3)
        return result.returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


def read_verified_envelope(app,policy):
    path=p.storage(app,'data')/'emmc-cleanup-catalog.json'
    if path.is_symlink() or not path.is_file():
        raise ValueError('invalid_catalog')
    with path.open('rb') as fd:
        raw=fd.read(LIMIT+1)
    if verify(raw,TRUSTED_KEYS)!=policy:
        raise ValueError('catalog_changed')
    return raw


def record_policy(app,policy):
    """Ratchet the root receipt on every verified sync, including revocations."""
    if not maintenance_available('emmc-policy-check'):
        return False
    try:
        raw=read_verified_envelope(app,policy)
        res=subprocess.run(['/usr/bin/sudo','-n',HELPER,'emmc-policy-check'],
                           input=raw,cwd='/',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
        return res.returncode==0 and json.loads(res.stdout)=={'revision':policy['revision']}
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return False


def sync_policy(app):
    _,_,policy,status=context(app)
    if policy is not None and not record_policy(app,policy):
        status='policy_not_confirmed'
    return dict(status=status,revision=policy['revision'] if policy else None)


def check(app):
    version,model,policy,status=context(app)
    rows=scan(policy,version,model) if policy is not None else []
    if policy is not None and not record_policy(app,policy):
        status='policy_not_confirmed'
    can_delete=status in ('fresh','offline','bundled') and bool(rows)
    if can_delete and not maintenance_available():
        status='maintenance_unavailable'
        can_delete=False
    cache_policy=apt_cache_policy.status()
    return dict(status=status,revision=policy['revision'] if policy else None,
                checked_at=datetime.now(timezone.utc).isoformat(),
                catalog_published_at=policy.get('published_at') if policy else None,
                files=rows,can_delete=can_delete,cache_policy=cache_policy,
                can_change_cache_policy=bool(cache_policy['managed']=='managed' and version and model and maintenance_available('emmc-cache-policy')))


def delete(app,body):
    if (set(body)!={'confirm','revision','selection'} or body['confirm'] is not True
            or type(body['revision']) is not int):
        raise ValueError('explicit_confirmation_required')
    version,model,policy,status=context(app)
    if status not in ('fresh','offline','bundled') or policy is None:
        raise ValueError('catalog_unavailable')
    if body['revision']!=policy['revision']:
        raise ValueError('catalog_changed')
    validate_selection(body['selection'],policy,version,model)
    if not maintenance_available():
        raise ValueError('maintenance_unavailable')
    raw=read_verified_envelope(app,policy)
    if not record_policy(app,policy):
        raise ValueError('policy_not_confirmed')
    request=json.dumps(dict(envelope=raw.decode('utf-8'),selection=body['selection'],model=model),ensure_ascii=False)
    try:
        completed=subprocess.run(['/usr/bin/sudo','-n',HELPER,'emmc-cleanup'],
                                 input=request.encode('utf-8'),cwd='/',
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
    except (OSError,subprocess.TimeoutExpired) as err:
        raise RuntimeError('maintenance_unavailable_recheck') from err
    if completed.returncode:
        # Never report success when the privileged process failed. Recheck
        # rather than replay, because deletion may have partially completed.
        raise RuntimeError('cleanup_failed_recheck')
    result=json.loads(completed.stdout)
    if not isinstance(result,dict) or not isinstance(result.get('results'),list):
        raise RuntimeError('cleanup_failed_recheck')
    return result


def expansion_check(app,mode="recommended"):
    report=emmc_diagnostics.inspect()
    state=printer_selection.state(app)
    if debian_version() is None or state['status']!='match' or state['selected']['manufacturer']!='artillery':
        return dict(report,plan_status='printer_or_os_unknown',plan=None)
    if not maintenance_available('emmc-expansion-check'):
        return dict(report,plan_status='maintenance_unavailable',plan=None)
    try:
        completed=subprocess.run(['/usr/bin/sudo','-n',HELPER,'emmc-expansion-check'],
                                 cwd='/',input=json.dumps({'mode':mode}).encode(),stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE,timeout=70)
        if completed.returncode or len(completed.stdout)>262144:
            return dict(report,plan_status='check_failed',plan=None)
        result=json.loads(completed.stdout)
        if not isinstance(result,dict) or result.get('can_expand') is not False:
            raise ValueError('invalid_plan')
        result['can_expand']=(result.get('plan_status')=='verified_plan' and bool(result.get('plan'))
                              and maintenance_available('emmc-expand'))
        return result
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return dict(report,plan_status='check_failed',plan=None)


def expand(app,body):
    if (set(body) not in ({'confirm','backup_confirmed','plan_id'},{'confirm','backup_confirmed','plan_id','mode'}) or body.get('mode','maximum') not in ('recommended','maximum') or body['confirm'] is not True
            or body['backup_confirmed'] is not True or not isinstance(body['plan_id'],str)):
        raise ValueError('explicit_backup_confirmation_required')
    state=printer_selection.state(app)
    if debian_version() is None or state['status']!='match' or state['selected']['manufacturer']!='artillery':
        raise ValueError('printer_or_os_unknown')
    if not maintenance_available('emmc-expand'):
        raise ValueError('maintenance_unavailable')
    try:
        # Never kill a running partition writer on a client timeout.
        completed=subprocess.run(['/usr/bin/sudo','-n',HELPER,'emmc-expand'],cwd='/',
                                 input=json.dumps(body).encode(),stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
        if completed.returncode or len(completed.stdout)>262144:
            raise RuntimeError('expansion_failed_recheck')
        result=json.loads(completed.stdout)
        if not isinstance(result,dict) or result.get('status') not in ('complete','needs_recheck'):
            raise RuntimeError('expansion_failed_recheck')
        return result
    except (OSError,ValueError) as err:
        raise RuntimeError('expansion_failed_recheck') from err


def health_report(report):
    result=storage_health.report(report)
    if not maintenance_available('emmc-health'):
        return result
    try:
        proc=subprocess.run(['/usr/bin/sudo','-n',HELPER,'emmc-health'],cwd='/',
                            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=12)
        if proc.returncode or len(proc.stdout)>4096:
            return result
        data=json.loads(proc.stdout)
        if (isinstance(data,dict) and all(data.get(k)==result.get(k) for k in ('device','partition'))
                and all(data.get(k) is None or type(data.get(k)) is int and data[k]>=0
                        for k in ('filesystem_errors','kernel_error_events'))):
            for key in ('filesystem_errors','kernel_error_events'):
                if data.get(key) is not None:
                    result[key]=data[key]
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        pass
    return result


def cache_prevention(app,body):
    if (set(body)!={'confirm','enabled'} or body['confirm'] is not True or body['enabled'] is not False):
        raise ValueError('explicit_confirmation_required')
    state=printer_selection.state(app)
    if debian_version() is None or state['status']!='match' or state['selected']['manufacturer']!='artillery':
        raise ValueError('printer_or_os_unknown')
    if not maintenance_available('emmc-cache-policy'):
        raise ValueError('maintenance_unavailable')
    try:
        proc=subprocess.run(['/usr/bin/sudo','-n',HELPER,'emmc-cache-policy'],cwd='/',
                             input=json.dumps(body).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
        if proc.returncode or len(proc.stdout)>4096:
            raise RuntimeError('cache_policy_failed_recheck')
        return json.loads(proc.stdout)
    except (OSError,ValueError,subprocess.TimeoutExpired) as err:
        raise RuntimeError('cache_policy_failed_recheck') from err


def handle(app,command,body):
    if not isinstance(body,dict):
        raise ValueError('invalid_request')
    if command=='emmc-catalog-sync':
        if body:
            raise ValueError('invalid_request')
        return sync_policy(app)
    if command=='emmc-check':
        if body:
            raise ValueError('invalid_request')
        return check(app)
    if command=='emmc-cache-policy':
        return cache_prevention(app,body)
    if command=='emmc-diagnose':
        if body:
            raise ValueError('invalid_request')
        report=emmc_diagnostics.inspect()
        summary=emmc_capacity.summary(report.get("filesystem_bytes"),inspector=lambda:report)
        report["partition_table_verified"]=summary["unallocated_bytes"] is not None
        report["health"]=health_report(report)
        return report
    if command=='emmc-expansion-check':
        if set(body)-{'mode'} or body.get('mode','recommended') not in ('recommended','maximum'):
            raise ValueError('invalid_request')
        return expansion_check(app,body.get('mode','recommended'))
    if command=='emmc-expand':
        return expand(app,body)
    if command=='emmc-delete':
        return delete(app,body)
    raise ValueError('invalid_request')
