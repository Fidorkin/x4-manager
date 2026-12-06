"""Read-only measurements for the root filesystem when it is on eMMC."""
import os
import re
from pathlib import Path

import psutil

DEVICE = re.compile(r"mmcblk[0-9]+")


def _read(path):
    try:
        return path.read_text(errors="replace").strip().replace("\x00", "")
    except OSError:
        return ""


def _root_emmc():
    try:
        device = os.stat("/")
        sys_path = Path("/sys/dev/block/{:d}:{:d}".format(
            os.major(device.st_dev), os.minor(device.st_dev)
        )).resolve(strict=True)
    except (OSError, ValueError):
        return None

    for path in (sys_path, *sys_path.parents):
        if DEVICE.fullmatch(path.name) and _read(path / "device/type").upper() == "MMC":
            return path.name
    return None


def emmc_usage():
    """Report available space only when root is verifiably on an MMC eMMC."""
    device = _root_emmc()
    if not device:
        return {"available": False, "reason": "emmc_unavailable"}

    try:
        usage = psutil.disk_usage("/")
        if usage.total <= 0 or min(usage.used, usage.free) < 0:
            raise ValueError()
        percent = round(usage.used * 100 / usage.total, 2)
        return {
            "available": True,
            "device": "/dev/" + device,
            "mount": "/",
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "percent": percent
        }
    except (OSError, ValueError):
        return {"available": False, "reason": "emmc_unavailable"}
