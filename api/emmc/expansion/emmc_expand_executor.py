"""Grow-only execution of a freshly verified eMMC plan; no automatic recovery."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from emmc.emmc_diagnostics import inspect, SECTOR
from emmc.expansion.emmc_expansion import (plan, run_readonly, validate_table, executable, device_node,
                            filesystem_size, dryrun_size, PlanError)

STATE=Path('/var/lib/x4-manager-local')


def digest(table):
    return hashlib.sha256(json.dumps(table,sort_keys=True).encode()).hexdigest()


def proposed_dump(output,original,partition,old_size,new_size):
    """Fail closed unless growpart's entire proposed table changes one size."""
    old_marker='# === old sfdisk -d ==='
    new_marker='# === new sfdisk -d ==='
    if output.count(old_marker)!=1 or output.count(new_marker)!=1:
        raise PlanError('unrecognized_growpart_dump')
    before,after=output.split(old_marker,1)[1].split(new_marker,1)
    def lines(text):
        return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    old=lines(original)
    if lines(before)!=old:
        raise PlanError('partition_dump_changed')
    pattern=re.compile(r'^'+re.escape(partition)+r'\s*:')
    expected=[]
    count=0
    for line in old:
        if pattern.match(line):
            match=re.search(r'\bsize=\s*(\d+)',line)
            if match is None or int(match[1])!=old_size:
                raise PlanError('partition_dump_changed')
            line=line[:match.start(1)]+str(new_size)+line[match.end(1):]
            count+=1
        expected.append(line)
    def normalize(row):
        return re.sub(r'\bsize=\s*','size=',row)
    if count!=1 or list(map(normalize,expected))!=list(map(normalize,lines(after))):
        raise PlanError('unsafe_growpart_dump')


def check_proposal(details,reader=run_readonly):
    if details['method']=='filesystem_only':
        return
    if details['method']!='partition_and_filesystem':
        raise PlanError('invalid_expansion_method')
    old_size=details['old_partition_bytes']//SECTOR
    target=details['target_partition_bytes']//SECTOR
    dump=reader('sfdisk','--dump',details['device'])
    output=reader('growpart','--dry-run',details['device'],str(details['partition_number']))
    if dryrun_size(output,details['partition_number'],
                   {'start':details['start_sector'],'size':old_size},target)!=target:
        raise PlanError('expansion_plan_changed')
    proposed_dump(output,dump,details['partition'],old_size,target)


def write_tool(name,*args):
    if name not in ('growpart','resize2fs'):
        raise PlanError('invalid_write_tool')
    # No deadline kills a disk writer mid-operation. The enclosing trusted
    # helper holds the maintenance lock until the child exits.
    completed=subprocess.run([executable(name),*args],cwd='/',
                             env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'},
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    if completed.returncode:
        raise PlanError('write_failed_'+name)


def sync_dir(path):
    fd=os.open(str(path),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_create(path,data):
    fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


class Journal:
    def __init__(self,table,dump,details,state=STATE,owner=0):
        info=state.lstat()
        if state.resolve()!=state or not stat.S_ISDIR(info.st_mode) or info.st_uid!=owner or info.st_mode&0o077:
            raise PlanError('unsafe_backup_directory')
        self.folder=Path(tempfile.mkdtemp(prefix='emmc-expansion-',dir=str(state)))
        durable_create(self.folder/'table.sfdisk',dump.encode())
        durable_create(self.folder/'table.json',json.dumps(table,sort_keys=True).encode())
        durable_create(self.folder/'plan.json',json.dumps(details,sort_keys=True).encode())
        sync_dir(self.folder)
        sync_dir(state)
        self.mark('prepared')

    def mark(self,status):
        # Append-only, fsync before each mutation. Never replay a partial
        # operation automatically, and never overwrite its original table.
        durable_create(self.folder/(status+'.json'),json.dumps({'status':status}).encode())
        sync_dir(self.folder)


def execute(request,idle,planner=plan,diagnose=inspect,reader=run_readonly,
            writer=write_tool,check_device=device_node,journal_factory=Journal):
    if (not isinstance(request,dict) or set(request) not in ({'confirm','backup_confirmed','plan_id'},{'confirm','backup_confirmed','plan_id','mode'})
            or request.get('mode','maximum') not in ('recommended','maximum')
            or request['confirm'] is not True or request['backup_confirmed'] is not True
            or not isinstance(request['plan_id'],str) or not re.fullmatch(r'[a-f0-9]{64}',request['plan_id'])):
        raise PlanError('explicit_backup_confirmation_required')
    idle()
    def requested_plan():
        return planner(mode=request['mode']) if 'mode' in request else planner()
    report=requested_plan()
    details=report.get('plan')
    if report.get('plan_status')!='verified_plan' or not details or details['plan_id']!=request['plan_id']:
        raise PlanError('expansion_plan_changed')
    disk,partition=details['device'],details['partition']
    old_size=details['old_partition_bytes']//SECTOR
    target=details['target_partition_bytes']//SECTOR
    def current_table():
        diagnostic=diagnose()
        if (diagnostic['status']!='confirmed' or diagnostic['filesystem']!='ext4'
                or diagnostic['read_only'] is not False
                or diagnostic['disk_dev']!=details['disk_dev']
                or diagnostic['partition_dev']!=details['partition_dev']
                or '/dev/'+diagnostic['device']!=disk or '/dev/'+diagnostic['partition']!=partition):
            raise PlanError('expansion_device_changed')
        check_device(disk,details['disk_dev'])
        check_device(partition,details['partition_dev'])
        table,current,maximum=validate_table(diagnostic,reader('sfdisk','--json',disk))
        reader('sfdisk','--verify',disk)
        return table,current,maximum
    old,current,maximum=current_table()
    if digest(old)!=details['partition_table_sha256'] or current['size']!=old_size or not old_size<=target<=maximum:
        raise PlanError('expansion_plan_changed')
    dump=reader('sfdisk','--dump',disk)
    if not dump.strip() or len(dump)>262144:
        raise PlanError('invalid_partition_backup')
    if details['method']=='partition_and_filesystem' and target>old_size:
        dryrun=reader('growpart','--dry-run',disk,str(details['partition_number']))
        if dryrun_size(dryrun,details['partition_number'],current,maximum)!=target:
            raise PlanError('expansion_plan_changed')
        proposed_dump(dryrun,dump,partition,old_size,target)
    elif details['method']!='filesystem_only' or target!=old_size:
        raise PlanError('invalid_expansion_method')
    journal=journal_factory(old,dump,details)
    # Recompute after backup; no writes if anything differs.
    idle()
    fresh=requested_plan()
    if fresh.get('plan_status')!='verified_plan' or fresh.get('plan')!=details:
        raise PlanError('expansion_plan_changed')
    expected=deepcopy(old)
    for row in expected['partitions']:
        if row['node']==partition:
            row['size']=target
    idle()
    if current_table()[0]!=old:
        raise PlanError('expansion_plan_changed')
    result={'status':'needs_recheck','backup':str(journal.folder)}
    try:
        if target>old_size:
            journal.mark('partition_started')
            writer('growpart',disk,str(details['partition_number']))
        table,part,_=current_table()
        if table!=expected or part['size']!=target:
            raise PlanError('partition_or_kernel_not_updated')
        journal.mark('partition_verified')
        idle()
        fs=filesystem_size(reader('tune2fs','-l',partition))
        if fs!=details['actual_filesystem_bytes'] or fs>=target*SECTOR:
            raise PlanError('filesystem_changed')
        journal.mark('filesystem_started')
        writer('resize2fs',partition)
        final_table,_,_=current_table()
        final_fs=filesystem_size(reader('tune2fs','-l',partition))
        if final_table!=expected or not fs<final_fs<=target*SECTOR or target*SECTOR-final_fs>=65536:
            raise PlanError('expansion_not_verified')
        journal.mark('complete')
        return dict(result,status='complete',filesystem_bytes=final_fs)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):
        # The table may already be larger. Do not shrink, restore it, or
        # reboot automatically. A new check can permit filesystem-only growth.
        try:
            journal.mark('needs_recheck')
        except OSError:
            pass
        return result
