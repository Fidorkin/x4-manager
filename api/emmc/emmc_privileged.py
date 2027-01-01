"""Entry embedded in the root-owned Manager maintenance executable."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import sys
import syslog

from emmc_catalog import strict_json, LIMIT
from emmc.cleanup.emmc_cleanup import debian_version
from emmc.cleanup.emmc_executor import run_signed, CleanupError
from emmc.policy.emmc_trust import TRUSTED_KEYS
from printer_profiles.detection import observation, x4_model

STATE = Path('/var/lib/x4-manager-local')
RECEIPT = 'emmc-revision.json'


def model():
    identified=x4_model(observation())
    if identified is None:
        raise CleanupError('printer_unknown')
    return identified


@contextmanager
def revision_guard(policy, envelope, directory=STATE, owner=0):
    """Root-owned high water mark prevents reusing an older signed policy."""
    if directory.resolve()!=directory:
        raise CleanupError('unsafe_policy_state')
    fd=os.open(str(directory),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        info=os.fstat(fd)
        if info.st_uid!=owner or info.st_mode&0o077:
            raise CleanupError('unsafe_policy_state')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        receipt=directory/RECEIPT
        payload=json.loads(envelope)['payload'].encode('utf-8')
        current={'revision':policy['revision'],'sha256':hashlib.sha256(payload).hexdigest()}
        if receipt.exists() or receipt.is_symlink():
            oldfd=os.open(RECEIPT,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
            with os.fdopen(oldfd,'rb') as stream:
                info=os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_uid!=owner
                        or info.st_nlink!=1 or info.st_mode&0o077):
                    raise CleanupError('unsafe_policy_state')
                old=json.loads(stream.read(4097))
            if (not isinstance(old,dict) or set(old)!=set(current)
                    or type(old['revision']) is not int or old['revision']<0):
                raise CleanupError('unsafe_policy_state')
            if current['revision']<old['revision'] or (current['revision']==old['revision'] and current!=old):
                raise CleanupError('policy_rollback')
            if current==old:
                yield
                return
        # Persist before deletion, including when a later safety check fails.
        with tempfile.NamedTemporaryFile(dir=str(directory),delete=False) as out:
            name=Path(out.name)
            try:
                out.write(json.dumps(current).encode())
                out.flush()
                os.fsync(out.fileno())
                os.replace(str(name),str(receipt))
                os.fsync(fd)
            finally:
                if name.exists():
                    name.unlink()
        yield
    finally:
        os.close(fd)


def main(idle):
    if os.geteuid()!=0 or not TRUSTED_KEYS:
        raise CleanupError('emmc_signing_not_configured')
    raw=sys.stdin.buffer.read(LIMIT+65537)
    if len(raw)>LIMIT+65536:
        raise CleanupError('invalid_request')
    # The envelope is nested as a string, and remains subject to verify's
    # separate limit. Reject duplicates at the outer boundary as well.
    request=strict_json(raw)
    def audit(action,path):
        syslog.syslog(syslog.LOG_NOTICE,'X4 eMMC: {} {}'.format(action,path))
    output=run_signed(request,TRUSTED_KEYS,debian_version(),model(),idle,audit,revision_guard)
    print(json.dumps({'results':output},ensure_ascii=False))


def expansion_check(idle):
    """Fixed read-only action, independent of cleanup catalog credentials."""
    if os.geteuid()!=0 or debian_version() is None:
        raise CleanupError('unsupported_os')
    model()
    idle()
    from emmc.expansion.emmc_expansion import plan, PlanError
    from emmc.expansion.emmc_expand_executor import check_proposal
    raw=sys.stdin.buffer.read(257)
    options=strict_json(raw) if raw else {}
    if not isinstance(options,dict) or set(options)-{'mode'} or options.get('mode','maximum') not in ('recommended','maximum'):
        raise CleanupError('invalid_request')
    report=plan(mode=options.get('mode','maximum'))
    if report.get('plan_status')=='verified_plan' and report.get('plan'):
        try:
            check_proposal(report['plan'])
        except (PlanError,OSError) as err:
            report['plan_status']=str(err) if isinstance(err,PlanError) else 'not_verified'
            report['plan']=None
    print(json.dumps(report,ensure_ascii=False))


def expansion_apply(idle):
    if os.geteuid()!=0 or debian_version() is None:
        raise CleanupError('unsupported_os')
    model()
    raw=sys.stdin.buffer.read(4097)
    if len(raw)>4096:
        raise CleanupError('invalid_request')
    from emmc.expansion.emmc_expand_executor import execute
    print(json.dumps(execute(strict_json(raw),idle),ensure_ascii=False))

def policy_check():
    """Record the highest verified revision even if no deletions are selected."""
    if os.geteuid()!=0 or not TRUSTED_KEYS:
        raise CleanupError('emmc_signing_not_configured')
    raw=sys.stdin.buffer.read(LIMIT+1)
    from emmc_catalog import verify
    policy=verify(raw,TRUSTED_KEYS)
    with revision_guard(policy,raw.decode('utf-8')):
        print(json.dumps({'revision':policy['revision']}))


def storage_diagnose():
    from emmc.diagnostics.storage_health import report
    if os.geteuid()!=0 or debian_version() is None:
        raise CleanupError('unsupported_os')
    model()
    print(json.dumps(report(),ensure_ascii=False))


def cache_prevention(idle):
    from emmc.cleanup.apt_cache_policy import change
    if os.geteuid()!=0 or debian_version() is None:
        raise CleanupError('unsupported_os')
    model()
    raw=sys.stdin.buffer.read(257)
    if len(raw)>256:
        raise CleanupError('invalid_request')
    request=strict_json(raw)
    if (not isinstance(request,dict) or set(request)!={'confirm','enabled'}
            or request['confirm'] is not True or type(request['enabled']) is not bool):
        raise CleanupError('invalid_request')
    print(json.dumps(change(request['enabled'],idle),ensure_ascii=False))
