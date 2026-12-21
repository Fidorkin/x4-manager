"""Read-only inspection of the root filesystem and its actual eMMC backing device."""
from datetime import datetime, timezone
import os
from pathlib import Path
import re

BLOCK = re.compile(r'mmcblk[0-9]+')
PART = re.compile(r'mmcblk[0-9]+p[0-9]+')
SECTOR = 512


def read_value(path):
    try:
        with path.open('r',encoding='ascii') as fd:
            value=fd.read(257).strip()
        return value if len(value)<=256 else None
    except (OSError,UnicodeError):
        return None


def number(path):
    value=read_value(path)
    if value is None or not value.isascii() or not value.isdigit() or len(value)>20:
        raise ValueError('invalid_sysfs_value')
    return int(value)


def mount_details(path, device):
    try:
        with path.open('r',encoding='utf-8') as fd:
            for line in fd:
                fields=line.split()
                if len(fields)<10 or fields[2]!=device or fields[4]!='/':
                    continue
                separator=fields.index('-')
                if separator<6 or len(fields)<separator+4:
                    continue
                return dict(filesystem=fields[separator+1],
                            read_only='ro' in fields[5].split(',') or
                            'ro' in fields[separator+3].split(','))
    except (OSError,ValueError,UnicodeError):
        pass
    return dict(filesystem=None,read_only=None)


def inspect(root=Path('/'), sysroot=Path('/sys'), mountinfo=Path('/proc/self/mountinfo'),
            device=None):
    """The injectable paths/device are for fixtures only, not request parameters."""
    if device is None:
        dev=os.stat(str(root)).st_dev
        device='{}:{}'.format(os.major(dev),os.minor(dev))
    result=dict(status='unconfirmed',checked_at=datetime.now(timezone.utc).isoformat(),
                mountpoint='/',device=None,partition=None,physical_bytes=None,
                partition_bytes=None,adjacent_bytes=None,manufacturer_id=None,
                model=None,wear_raw=None,pre_eol_raw=None,
                expansion_status='unconfirmed',can_expand=False)
    result.update(mount_details(mountinfo,device))
    try:
        fs=os.statvfs(str(root))
        result.update(filesystem_bytes=fs.f_blocks*fs.f_frsize,
                      used_bytes=(fs.f_blocks-fs.f_bfree)*fs.f_frsize,
                      available_bytes=fs.f_bavail*fs.f_frsize)
    except OSError:
        return result
    try:
        node=(sysroot/'dev/block'/device).resolve(strict=True)
        devices=(sysroot/'devices').resolve(strict=True)
        node.relative_to(devices)
        if not PART.fullmatch(node.name):
            return result
        disk=node.parent
        if not BLOCK.fullmatch(disk.name) or not node.name.startswith(disk.name+'p'):
            return result
        # Reject SD cards and device mapper / overlays. The root partition
        # must map directly to an MMC device, and sysfs must agree on dev_t.
        if read_value(disk/'device/type')!='MMC' or read_value(node/'dev')!=device:
            return result
        capacity=number(disk/'size')
        start=number(node/'start')
        length=number(node/'size')
        if capacity<=0 or length<=0 or start<=0 or start+length>capacity:
            return result
        result.update(status='confirmed',device=disk.name,partition=node.name,
                      physical_bytes=capacity*SECTOR,partition_bytes=length*SECTOR,
                      partition_start_sector=start,partition_sectors=length,
                      disk_dev=read_value(disk/'dev'),partition_dev=device,
                      manufacturer_id=read_value(disk/'device/manfid'),
                      model=read_value(disk/'device/name'),
                      wear_raw=read_value(disk/'device/life_time'),
                      pre_eol_raw=read_value(disk/'device/pre_eol_info'))
        ranges=[]
        partitions={node.name:{'start':start,'size':length}}
        for child in disk.iterdir():
            if child.name==node.name or not PART.fullmatch(child.name):
                continue
            if child.is_symlink() or not child.is_dir():
                raise ValueError('invalid_partition')
            other_start=number(child/'start')
            other_length=number(child/'size')
            if other_start<=0 or other_length<=0 or other_start+other_length>capacity:
                raise ValueError('invalid_partition')
            if start<other_start+other_length and other_start<start+length:
                raise ValueError('overlap')
            ranges.append((other_start,other_length))
            partitions[child.name]={'start':other_start,'size':other_length}
        for index,(left,left_size) in enumerate(sorted(ranges)):
            right=sorted(ranges)[index+1:]
            if right and left+left_size>right[0][0]:
                raise ValueError('overlap')
        boundary=min([other for other,_ in ranges if other>=start+length] or [capacity])
        result['adjacent_bytes']=(boundary-start-length)*SECTOR
        result['partitions']=partitions
        try:
            result['logical_sector_bytes']=number(disk/'queue/logical_block_size')
        except (OSError,ValueError):
            result['logical_sector_bytes']=None
        if result['filesystem']!='ext4' or result['read_only'] is not False or number(disk/'ro')!=0 or number(node/'ro')!=0:
            result['expansion_status']='unsupported_or_readonly'
        elif result['adjacent_bytes']>0:
            # Raw gap includes partition-table reserved sectors. It is not
            # an authorization to change the partition table.
            result['expansion_status']='partition_table_check_required'
        else:
            result['expansion_status']='no_adjacent_space'
    except (OSError,ValueError,RuntimeError):
        # Even if the physical device was identified, an incomplete partition
        # inventory must never be treated as an expansion authorization.
        result['expansion_status']='unconfirmed'
        result['adjacent_bytes']=None
    return result
