"""Read-only, verified eMMC tail capacity; never authorizes expansion.

A gap in sysfs is not sufficient: GPT reserves sectors at the end of the disk.
Only report space after the *last* partition inside the verified usable range.
"""
import json
import os
import stat
import subprocess

from emmc.emmc_diagnostics import inspect, BLOCK, PART, SECTOR
from emmc.expansion.emmc_expansion import validate_table, run_readonly, device_node

HELPER = '/usr/local/sbin/x4-manager-maintenance'


def verified_tail(diagnostic=None, runner=run_readonly, check_device=device_node):
    report = inspect() if diagnostic is None else diagnostic
    result = dict(status='unconfirmed', unallocated_bytes=None)
    try:
        if report['status'] != 'confirmed' or report.get('partitions') is None:
            return result
        name, partition = report['device'], report['partition']
        if not BLOCK.fullmatch(name) or not PART.fullmatch(partition) or not partition.startswith(name+'p'):
            return result
        disk = '/dev/'+name
        check_device(disk, report['disk_dev'])
        check_device('/dev/'+partition, report['partition_dev'])
        raw = runner('sfdisk', '--json', disk)
        table, _, _ = validate_table(report, raw)
        runner('sfdisk', '--verify', disk)
        if json.loads(runner('sfdisk', '--json', disk)) != json.loads(raw):
            return result
        # validate_table checks all entries against sysfs and rejects extended
        # DOS partitions, invalid GPT boundaries and overlapping entries.
        end = max(p['start']+p['size'] for p in report['partitions'].values())
        last = table.get('lastlba', report['physical_bytes']//SECTOR-1)
        if last+1 < end:
            return result
        return dict(status='confirmed', unallocated_bytes=(last+1-end)*SECTOR,
                    device=name, partition=partition, physical_bytes=report['physical_bytes'],
                    partition_bytes=report['partition_bytes'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return result


def helper_report():
    """Fixed root-owned command, no user-controlled argument or input."""
    info = os.lstat(HELPER)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        return None
    proc = subprocess.run(['/usr/bin/sudo', '-n', HELPER, 'emmc-capacity'],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, cwd='/', timeout=8)
    if proc.returncode or len(proc.stdout)>4096:
        return None
    return json.loads(proc.stdout)


def summary(total_bytes, inspector=inspect, query=helper_report):
    """Match the privileged result to the current unprivileged kernel map."""
    result = dict(backing_device_confirmed=False, unallocated_bytes=None, physical_bytes=None)
    try:
        local = inspector()
        if local.get('status')!='confirmed' or local.get('filesystem_bytes')!=total_bytes:
            return result
        result.update(backing_device_confirmed=True, physical_bytes=local['physical_bytes'])
        if not local.get('partitions'):
            return result
        report = query()
        if not isinstance(report, dict) or report.get('status')!='confirmed':
            return result
        if any(report.get(k)!=local.get(k) for k in ('device','partition','physical_bytes','partition_bytes')):
            return result
        tail = report.get('unallocated_bytes')
        if type(tail) is int and 0<=tail<=local['physical_bytes']-local['partition_bytes']:
            result['unallocated_bytes'] = tail
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        pass
    return result
