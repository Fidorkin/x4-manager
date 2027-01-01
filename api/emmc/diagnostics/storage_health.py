"""Read-only, device-specific error observations. Not a media surface test."""
from pathlib import Path
import re
import subprocess

from emmc.emmc_diagnostics import inspect, number, BLOCK, PART


def kernel_log():
    for path in ('/bin/dmesg','/usr/bin/dmesg'):
        if not Path(path).is_file():
            continue
        try:
            proc=subprocess.run([path,'--color=never'],cwd='/',stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},timeout=8)
            if proc.returncode==0 and 0<len(proc.stdout)<=8*1024*1024:
                return proc.stdout.decode('utf-8',errors='replace')
        except (OSError,subprocess.TimeoutExpired):
            pass
    return None


def count_errors(log,disk,host=None):
    if log is None:
        return None
    device=re.compile(r'(?<![\w])'+re.escape(disk)+r'(?:p[0-9]+|boot[01]|rpmb)?(?![\w])')
    controller=re.compile(r'(?<![\w])'+re.escape(host)+r'(?=[:\s])') if host else None
    failure=re.compile(r'\b(?:errors?(?=\s|:|-)|(?:i/o error|timed?\s*out|timeout|crc error|failed|failure|corrupt(?:ed|ion)?)\b)',re.I)
    return sum(1 for line in log.splitlines()
               if (device.search(line) or (controller and controller.search(line)))
               and failure.search(line))


def report(diagnostic=None,sysroot=Path('/sys'),reader=kernel_log):
    d=inspect() if diagnostic is None else diagnostic
    result=dict(device=d.get('device'),partition=d.get('partition'),filesystem_errors=None,
                kernel_error_events=None)
    disk,part=result['device'],result['partition']
    if (d.get('status')!='confirmed' or not isinstance(disk,str) or not BLOCK.fullmatch(disk)
            or not isinstance(part,str) or not PART.fullmatch(part) or not part.startswith(disk+'p')):
        return result
    if d.get('filesystem')=='ext4':
        try:
            result['filesystem_errors']=number(sysroot/'fs/ext4'/part/'errors_count')
        except (OSError,ValueError):
            pass
    host=None
    try:
        # The card path identifies the eMMC controller, not an unrelated SDIO host.
        card=(sysroot/'class/block'/disk/'device').resolve(strict=True).name
        match=re.fullmatch(r'(mmc[0-9]+):[0-9a-fA-F]+',card)
        if match:
            host=match[1]
    except (OSError,RuntimeError):
        pass
    result['kernel_error_events']=count_errors(reader(),disk,host)
    return result
