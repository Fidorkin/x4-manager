"""Conservative, read-only eMMC expansion planning. No partition writes.

A plan is advisory, never an authorization. The future mutation path must
recompute it inside the trusted helper, verify a backup and run on idle.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

from emmc.emmc_diagnostics import inspect, BLOCK, PART, SECTOR

MIN_GROW_BYTES=10*1024*1024
TOOLS={
    'sfdisk':('/usr/sbin/sfdisk','/sbin/sfdisk'),
    'tune2fs':('/usr/sbin/tune2fs','/sbin/tune2fs'),
    'resize2fs':('/usr/sbin/resize2fs','/sbin/resize2fs'),
    'growpart':('/usr/bin/growpart',),
}


class PlanError(ValueError):
    pass


def executable(name):
    for candidate in TOOLS[name]:
        try:
            path=Path(candidate).resolve(strict=True)
            info=path.stat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=0
                    or info.st_mode&0o022 or not info.st_mode&0o111):
                continue
            if any(parent.stat().st_uid!=0 or parent.stat().st_mode&0o022 for parent in path.parents):
                continue
            return str(path)
        except (OSError,RuntimeError):
            continue
    raise PlanError('missing_'+name)


def run_readonly(name,*args):
    tool=executable(name)
    try:
        result=subprocess.run([tool,*args],stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              cwd='/',env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'},
                              timeout=15)
    except (OSError,subprocess.TimeoutExpired) as err:
        raise PlanError('tool_failed_'+name) from err
    if len(result.stdout)>262144 or len(result.stderr)>262144:
        raise PlanError('tool_output_too_large')
    if result.returncode:
        if name=='growpart' and result.returncode==1:
            raise PlanError('growpart_no_space')
        raise PlanError('tool_failed_'+name)
    try:
        return (result.stdout+(b"\n"+result.stderr if name=="growpart" else b"")).decode('utf-8')
    except UnicodeError as err:
        raise PlanError('tool_output_invalid') from err


def positive(value):
    if type(value) is not int or value<=0:
        raise PlanError('invalid_partition_table')
    return value


def validate_table(diagnostic,raw):
    """Match every on-disk entry against the kernel's current partition map."""
    if diagnostic.get('logical_sector_bytes')!=SECTOR:
        raise PlanError('unsupported_sector_size')
    try:
        table=json.loads(raw)['partitiontable']
        disk='/dev/'+diagnostic['device']
        root='/dev/'+diagnostic['partition']
        if (table['device']!=disk or table['unit']!='sectors'
                or table.get('sectorsize',SECTOR)!=SECTOR
                or table['label'] not in ('dos','gpt') or not isinstance(table['partitions'],list)):
            raise PlanError('unsupported_partition_table')
        capacity=positive(diagnostic['physical_bytes'])//SECTOR
        last=table.get('lastlba',capacity-1)
        if table['label']=='gpt' and 'lastlba' not in table:
            raise PlanError('unknown_gpt_boundary')
        if type(last) is not int or not 0<last<capacity:
            raise PlanError('invalid_partition_boundary')
        entries={}
        for part in table['partitions']:
            node=part['node']
            if not isinstance(node,str) or not re.fullmatch(re.escape(disk)+r'p[1-9][0-9]*',node) or node in entries:
                raise PlanError('invalid_partition_table')
            if table['label']=='dos':
                # Extended/logical or protective partitions require a separate
                # explicit adapter; never treat them as normal free space.
                part_type=int(part['type'],16)
                if int(node.split('p')[-1])>4 or part_type in (0x05,0x0f,0x85,0xee):
                    raise PlanError('unsupported_extended_partition')
            start,size=positive(part['start']),positive(part['size'])
            if start+size-1>last:
                raise PlanError('invalid_partition_boundary')
            entries[node]={'start':start,'size':size}
        if entries!={'/dev/'+name:part for name,part in diagnostic['partitions'].items()}:
            raise PlanError('partition_table_mismatch')
        ordered=sorted(entries.values(),key=lambda row:row['start'])
        if any(left['start']+left['size']>right['start'] for left,right in zip(ordered,ordered[1:])):
            raise PlanError('overlapping_partitions')
        current=entries[root]
        next_start=min([p['start'] for p in ordered if p['start']>current['start']] or [last+1])
        return table,current,min(last+1,next_start)-current['start']
    except (KeyError,TypeError,AttributeError,ValueError) as err:
        if isinstance(err,PlanError):
            raise
        raise PlanError('invalid_partition_table') from err


def filesystem_size(raw):
    values={}
    for line in raw.splitlines():
        key,sep,value=line.partition(':')
        if sep and key in ('Block count','Block size'):
            value=value.strip()
            if key in values or not value.isascii() or not value.isdigit() or len(value)>20:
                raise PlanError('invalid_ext4_superblock')
            values[key]=int(value)
    try:
        blocks,size=positive(values['Block count']),positive(values['Block size'])
    except KeyError as err:
        raise PlanError('invalid_ext4_superblock') from err
    if size not in (1024,2048,4096,8192,16384,32768,65536):
        raise PlanError('invalid_ext4_superblock')
    return blocks*size


def dryrun_size(output,number,current,maximum):
    pattern=(r'(?m)^CHANGE[ D]*:\s*partition=(\d+)\s+start=(\d+)\s+'
             r'old:\s*size=(\d+)\s+end=(\d+)\s+new:\s*size=(\d+)[,\s]+end=(\d+)\s*$')
    found=re.findall(pattern,output)
    if len(found)!=1:
        raise PlanError('unrecognized_growpart_plan')
    part,start,old,old_end,new,new_end=map(int,found[0])
    if (part!=number or start!=current['start'] or old!=current['size']
            or not old<new<=maximum or old_end not in (start+old-1,start+old)
            or new_end-old_end!=new-old):
        raise PlanError('unsafe_growpart_plan')
    return new


def device_node(path,expected):
    info=os.stat(path,follow_symlinks=False)
    if not stat.S_ISBLK(info.st_mode) or '{}:{}'.format(os.major(info.st_rdev),os.minor(info.st_rdev))!=expected:
        raise PlanError('device_node_mismatch')


def armbian_reserve(capacity,script=Path('/usr/lib/armbian/armbian-resize-filesystem'),
                    release=Path('/etc/armbian-release'),root=Path('/root')):
    """Recognize only the standard Armbian reserve policy; never execute it."""
    try:
        if not release.is_file() or (root/'.rootfs_resize').exists() or (root/'.no_rootfs_resize').exists():
            return None
        info=script.stat()
        if info.st_uid!=0 or info.st_mode&0o022 or not stat.S_ISREG(info.st_mode) or info.st_size>65536:
            return None
        raw=script.read_text()
        if not all(token in raw for token in ('capacity -lt 5','capacity -lt 9',
                '$2 * 95 / 3276800','$2 * 98 / 3276800','$2 * 99 / 3276800')):
            return None
        gib=capacity*SECTOR//(1024**3)
        percent=95 if gib<5 else 98 if gib<9 else 99
        # Round down to a 16 MiB boundary: do not leave less than the nominal reserve.
        return capacity-(capacity*percent//(100*32768))*32768
    except (OSError,ValueError,UnicodeError):
        return None


def plan(diagnostic=None,runner=run_readonly,check_device=device_node,find_tool=executable,
         mode='maximum',reserve_policy=armbian_reserve):
    diagnostic=inspect() if diagnostic is None else diagnostic
    result=dict(diagnostic,can_expand=False,plan_status='not_verified',plan=None,mode=mode,
                reserve_bytes=None,planned_growth_bytes=None,table_label=None,partition_tool=None,filesystem_tool=None)
    try:
        if mode not in ('recommended','maximum'):raise PlanError('invalid_expansion_mode')
        if (diagnostic['status']!='confirmed' or diagnostic['filesystem']!='ext4'
                or diagnostic['read_only'] is not False
                or diagnostic['expansion_status'] not in ('partition_table_check_required','no_adjacent_space')):
            raise PlanError('unsupported_or_unconfirmed')
        disk_name,part_name=diagnostic['device'],diagnostic['partition']
        if not BLOCK.fullmatch(disk_name) or not PART.fullmatch(part_name) or not part_name.startswith(disk_name+'p'):
            raise PlanError('invalid_device')
        disk,partition='/dev/'+disk_name,'/dev/'+part_name
        number=int(part_name.rsplit('p',1)[1])
        check_device(disk,diagnostic['disk_dev'])
        check_device(partition,diagnostic['partition_dev'])
        raw=runner('sfdisk','--json',disk)
        table,current,maximum=validate_table(diagnostic,raw)
        runner('sfdisk','--verify',disk)
        result['table_label']=table['label']
        result['partition_tool']='sfdisk'
        actual_fs=filesystem_size(runner('tune2fs','-l',partition))
        old_bytes=current['size']*SECTOR
        if actual_fs>old_bytes:
            raise PlanError('filesystem_larger_than_partition')
        target=current['size']
        method='filesystem_only'
        capacity=diagnostic['physical_bytes']//SECTOR
        if mode=='recommended':
            reserved=reserve_policy(capacity)
            if reserved is None:
                raise PlanError('reserve_unknown')
            # The reserve applies to the disk tail, not unused space before another partition.
            limit=max(target,min(maximum,capacity-reserved-current['start']))
        else:
            reserved=0
            limit=maximum
        result['reserve_bytes']=max(0,capacity-(current['start']+limit))*SECTOR if current['start']+maximum>=capacity-34 else reserved*SECTOR
        result['planned_growth_bytes']=max(0,limit-target)*SECTOR
        # The filesystem tool is required for either growth method.
        find_tool('resize2fs')
        result['filesystem_tool']='resize2fs'
        if (limit-target)*SECTOR>=MIN_GROW_BYTES:
            if limit!=maximum:
                # The stock growpart writer cannot be given this exact boundary.
                # Publish a read-only proposal until a bounded writer is validated.
                raise PlanError('method_requires_validation')
            try:
                output=runner('growpart','--dry-run',disk,str(number))
                target=dryrun_size(output,number,current,maximum)
                result['partition_tool']='growpart'
                method='partition_and_filesystem'
            except PlanError as err:
                if str(err)=='missing_growpart':
                    # sfdisk already verified the full table. This is a geometric
                    # proposal only, not authorization to modify a mounted root.
                    raise PlanError('method_requires_validation')
                if str(err)!='growpart_no_space':
                    raise
        if target*SECTOR-actual_fs<MIN_GROW_BYTES:
            result['plan_status']='nothing_to_expand'
            return result
        # A fresh comparison catches table changes during the read-only plan.
        if json.loads(runner('sfdisk','--json',disk))!=json.loads(raw):
            raise PlanError('partition_table_changed')
        result['plan_status']='verified_plan'
        result['plan']={'mode':mode,'method':method,'device':disk,'partition':partition,
                        'partition_number':number,'start_sector':current['start'],
                        'old_partition_bytes':old_bytes,'target_partition_bytes':target*SECTOR,
                        'actual_filesystem_bytes':actual_fs,'partition_table_sha256':
                        hashlib.sha256(json.dumps(table,sort_keys=True).encode()).hexdigest(),
                        'disk_dev':diagnostic['disk_dev'],'partition_dev':diagnostic['partition_dev']}
        result['plan']['plan_id']=hashlib.sha256(json.dumps(result['plan'],sort_keys=True).encode()).hexdigest()
    except (PlanError,OSError,KeyError,TypeError,ValueError) as err:
        result['plan_status']=str(err) if isinstance(err,PlanError) else 'not_verified'
    return result
