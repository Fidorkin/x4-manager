"""Bounded read-only host facts; do not expose serial numbers, addresses or paths."""
import os
from pathlib import Path
import re
from .rule_table import TEXT_PATTERN


def read_text(path, limit=65536):
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return None
        return raw.decode('ascii').strip()
    except (OSError, UnicodeError):
        return None


def text(value):
    return value if isinstance(value, str) and re.fullmatch(TEXT_PATTERN, value) else None


def compatible(path):
    raw = read_text(path, 1024)
    if not raw:
        return None
    return text('; '.join(item for item in raw.split('\0') if item))


def cpu(path, cores):
    raw = read_text(path)
    if not raw:
        return None
    values = {}
    for line in raw.splitlines():
        key, sep, value = line.partition(':')
        if sep:
            values[key.strip()] = value.strip()
    model = values.get('Hardware') or values.get('model name') or values.get('Processor')
    if not model and values.get('CPU implementer') and values.get('CPU part'):
        model = 'implementer=' + values['CPU implementer'] + '; part=' + values['CPU part']
    if not model or not cores:
        return None
    return text('{}; cores={}'.format(model, cores))


def ram(path):
    raw = read_text(path)
    match = re.search(r'^MemTotal:\s+(\d+)\s+kB\s*$', raw or '', re.M)
    return int(match.group(1)) / 1024 if match else None


def emmc(sys_dev, root_dev):
    """Only identify the root filesystem's eMMC; never read unique CID or serial."""
    try:
        block = (sys_dev / '{}:{}'.format(os.major(root_dev), os.minor(root_dev))).resolve(strict=True)
        disk = block.parent if (block / 'partition').is_file() else block
        if not re.fullmatch(r'mmcblk\d+', disk.name) or read_text(disk / 'device/type', 64) != 'MMC':
            return None
        name = read_text(disk / 'device/name', 128)
        manufacturer = read_text(disk / 'device/manfid', 64)
        sectors = read_text(disk / 'size', 64)
        if not name or not manufacturer or not sectors or not sectors.isdigit():
            return None
        return text('{}; manfid={}; MiB={}'.format(name, manufacturer, int(sectors) * 512 // 1048576))
    except (OSError, ValueError, OverflowError):
        return None


def collect(proc=Path('/proc'), sys_dev=Path('/sys/dev/block'), root=Path('/')):
    try:
        storage = emmc(sys_dev, root.stat().st_dev)
    except OSError:
        storage = None
    return dict(device_compatible=compatible(proc / 'device-tree/compatible'),
                cpu=cpu(proc / 'cpuinfo', os.cpu_count()), ram=ram(proc / 'meminfo'),
                emmc_model=storage)
