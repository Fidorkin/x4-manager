"""Fixed XRDP package maintenance; never run caller-supplied commands."""
import subprocess
from rdp import rdp_diagnostics as diag
from operations import operation_progress

ENV = {'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C',
       'DEBIAN_FRONTEND':'noninteractive','HOME':'/root'}


def allowed(report, action):
    if report.get('debian') not in ('10','11','12'):
        return False
    if action=='install':
        return (report.get('package')=='absent' and report.get('port_listening') is False
                and (report.get('unit')=='not-found' or
                     (report.get('unit')=='masked' and report.get('debian_removal_mask') is True)))
    return action=='remove' and report.get('package')=='installed'


def command(action):
    base=['/usr/bin/apt-get','-o','APT::Get::AutomaticRemove=false',
          '-o','Dir::Cache::pkgcache=','-o','Dir::Cache::srcpkgcache=',
          '-o','Acquire::Retries=0','-o','Acquire::http::Timeout=15',
          '-o','Acquire::https::Timeout=15']
    if action=='install':
        return base+['--no-install-recommends','--no-upgrade','--no-remove','install','xrdp','xorgxrdp']
    if action=='remove':
        return base+['remove','xrdp']
    raise ValueError('Unknown package action')


def validate_plan(plan, action):
    changes=[]
    for line in plan.splitlines():
        words=line.split()
        if not words or words[0] not in ('Inst','Remv','Conf','Purg'):
            continue
        if len(words)<2:
            raise RuntimeError('Invalid APT plan')
        verb,name=words[:2]
        name=name.split(':',1)[0]
        if action=='install':
            # A bracketed previous version means an installed package would change.
            if verb not in ('Inst','Conf') or (verb=='Inst' and (len(words)<3 or words[2].startswith('['))):
                raise RuntimeError('APT would change an existing package')
            if verb=='Inst':
                changes.append(name)
            elif name not in changes:
                raise RuntimeError('APT would configure an existing package')
        elif verb!='Remv' or name!='xrdp':
            raise RuntimeError('APT would change another package')
        else:
            changes.append(name)
    if 'xrdp' not in changes:
        raise RuntimeError('APT did not plan the requested change')


def run(args, timeout):
    return subprocess.run(args,cwd='/',env=ENV,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          encoding='utf-8',errors='replace',timeout=timeout,check=True).stdout


def apt_stage(line, progress):
    # LC_ALL=C; these messages are emitted by APT/dpkg during real work.
    if line.startswith(('Get:', 'dlstatus:')):
        progress('download')
    elif line.startswith(('Preparing to unpack ', 'Unpacking ')):
        progress('unpack')
    elif line.startswith(('Setting up ', 'Processing triggers for ')):
        progress('configure')
    elif line.startswith('Removing '):
        progress('remove')


def apply(action, idle, progress=None):
    if progress: progress('check')
    args=command(action)
    idle()
    report=diag.inspect()
    if action=="install":
        from rdp.packages import rdp_repositories
        if rdp_repositories.status(report.get("debian")) in ("legacy","unsupported"):
            raise RuntimeError("Repair Debian repositories first")
    if not allowed(report,action):
        raise RuntimeError('XRDP package action unavailable')
    if progress: progress('apt_plan')
    validate_plan(run(args[:1]+['-s']+args[1:],30),action)
    idle()
    checked=diag.inspect()
    if not allowed(checked,action):
        raise RuntimeError('XRDP status changed')
    if action=='install' and report.get('unit')!=checked.get('unit'):
        raise RuntimeError('XRDP service state changed')
    # No apt update, repository edits, autoremove, purge or forced options.
    command_line=args[:1]+['-y']+args[1:]
    if progress:
        progress('apt_apply' if action=='install' else 'remove')
        if operation_progress.consume(command_line,480,lambda line: apt_stage(line,progress),env=ENV):
            raise RuntimeError('APT package action failed')
        progress('verify')
    else:
        run(command_line,480)
    expected='installed' if action=='install' else 'absent'
    if diag.package_state()!=expected:
        raise RuntimeError('XRDP package change not verified')
    if action=='install' and checked.get('debian_removal_mask') is True:
        if diag.inspect().get('unit') not in ('loaded','not-found'):
            raise RuntimeError('XRDP Debian mask was not cleared by the package')
