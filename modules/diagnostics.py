import os
import glob
import json
import socket
import subprocess
import urllib.request
from pathlib import Path

import psutil


def read(path):
    try:
        return Path(path).read_text().strip().replace("\x00", "")
    except (OSError, ValueError):
        return None


def run(args, timeout=5):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "LC_ALL": "C"}
        )

        return {
            "ok": result.returncode == 0,
            "output": result.stdout.strip(),
            "error": result.stderr.strip()
        }

    except Exception as error:
        return {
            "ok": False,
            "output": "",
            "error": str(error)
        }


def moonraker(path):
    try:
        url = "http://127.0.0.1:7125" + path

        with urllib.request.urlopen(url, timeout=3) as response:
            return json.load(response).get("result", {})

    except Exception:
        return {}


# Процессор и частоты

def cpu():
    result = run(["lscpu", "-J"])
    info = {}

    if result["ok"]:
        try:
            for item in json.loads(result["output"])["lscpu"]:
                info[item["field"].strip(":")] = item["data"]
        except (ValueError, KeyError):
            pass

    frequencies = []

    for path in sorted(glob.glob(
        "/sys/devices/system/cpu/cpufreq/policy*"
    )):
        item = {"policy": os.path.basename(path)}

        for key in [
            "scaling_cur_freq",
            "scaling_min_freq",
            "scaling_max_freq",
            "cpuinfo_max_freq",
            "scaling_governor"
        ]:
            item[key] = read(f"{path}/{key}")

        frequencies.append(item)

    return {
        "model": info.get("Model name"),
        "architecture": info.get("Architecture"),
        "cores": psutil.cpu_count(),
        "usage": psutil.cpu_percent(interval=0.1),
        "per_core": psutil.cpu_percent(
            interval=0.1,
            percpu=True
        ),
        "frequencies": frequencies
    }


# Температурные датчики

def temperatures():
    result = []

    for path in sorted(glob.glob(
        "/sys/class/thermal/thermal_zone*"
    )):
        value = read(f"{path}/temp")

        try:
            value = round(float(value) / 1000, 1)
        except (TypeError, ValueError):
            value = None

        result.append({
            "sensor": os.path.basename(path),
            "type": read(f"{path}/type"),
            "temperature": value
        })

    return result


# Накопители eMMC

def emmc():
    result = []

    for path in sorted(glob.glob(
        "/sys/block/mmcblk*"
    )):
        name = os.path.basename(path)

        if not name[6:].isdigit():
            continue

        if read(f"{path}/device/type") != "MMC":
            continue

        item = {
            "device": "/dev/" + name
        }

        for key in [
            "name", "manfid", "oemid",
            "date", "fwrev", "hwrev",
            "serial", "cid", "csd",
            "life_time", "pre_eol_info"
        ]:
            item[key] = read(f"{path}/device/{key}")

        size = read(f"{path}/size")

        item["size_bytes"] = (
            int(size) * 512 if size and size.isdigit()
            else None
        )

        result.append(item)

    return result


# Оперативная память и ZRAM

def memory():
    zram = []

    for path in sorted(glob.glob("/sys/block/zram*")):
        zram.append({
            "device": os.path.basename(path),
            "disksize": read(f"{path}/disksize"),
            "algorithm": read(f"{path}/comp_algorithm"),
            "mm_stat": read(f"{path}/mm_stat")
        })

    return {
        "ram": psutil.virtual_memory()._asdict(),
        "swap": psutil.swap_memory()._asdict(),
        "zram": zram
    }


# Сетевые интерфейсы

def network():
    addresses = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    counters = psutil.net_io_counters(pernic=True)

    result = {}

    for name, entries in addresses.items():
        result[name] = {
            "addresses": [
                {
                    "family": entry.family.name,
                    "address": entry.address,
                    "netmask": entry.netmask
                }
                for entry in entries
            ],
            "status": (
                stats[name]._asdict()
                if name in stats else {}
            ),
            "traffic": (
                counters[name]._asdict()
                if name in counters else {}
            )
        }

    return {
        "hostname": socket.gethostname(),
        "interfaces": result,
        "routes": run(["ip", "route"])
    }


# Все MCU, зарегистрированные в Klipper

def mcu():
    objects = moonraker(
        "/printer/objects/list"
    ).get("objects", [])

    names = [
        name for name in objects
        if name == "mcu" or name.startswith("mcu ")
    ]

    result = {}

    for name in names:
        query = urllib.parse.urlencode({name: ""})

        data = moonraker(
            "/printer/objects/query?" + query
        ).get("status", {}).get(name, {})

        constants = data.get("mcu_constants", {})

        result[name] = {
            "version": data.get("mcu_version"),
            "type": constants.get("MCU"),
            "clock": constants.get("CLOCK_FREQ"),
            "build": data.get("mcu_build_versions"),
            "kconfig": data.get("mcu_kconfig"),
            "stats": data.get("last_stats", {})
        }

    return {
        "controllers": result,
        "serial": [
            {
                "id": os.path.basename(path),
                "device": os.path.realpath(path)
            }
            for path in glob.glob("/dev/serial/by-id/*")
        ],
        "usb": run(["lsusb"]),
        "usb_tree": run(["lsusb", "-t"])
    }


# Версии программ

def software():
    printer = moonraker("/printer/info")
    server = moonraker("/server/info")

    fluidd = read("/home/mks/fluidd/release_info.json")

    try:
        fluidd = json.loads(fluidd) if fluidd else {}
    except ValueError:
        fluidd = {}

    return {
        "os": read("/etc/os-release"),
        "kernel": run(["uname", "-r"])["output"],
        "klipper": printer.get("software_version"),
        "klipper_state": printer.get("state"),
        "moonraker": server.get("moonraker_version"),
        "moonraker_api": server.get("api_version_string"),
        "moonraker_warnings": server.get("warnings", []),
        "fluidd": fluidd,
        "python_system": run(
            ["/usr/bin/python3", "--version"]
        )["output"],
        "python_klipper": run(
            ["/home/mks/klippy-env/bin/python", "--version"]
        )["output"],
        "python_moonraker": run(
            ["/home/mks/moonraker-env/bin/python", "--version"]
        )["output"],
        "python_manager": run(
            ["/opt/x4-manager/venv/bin/python", "--version"]
        )["output"],
        "nginx": run(["/usr/sbin/nginx", "-v"])["error"],
        "makerbase_client": run([
            "systemctl", "show",
            "makerbase-client", "-p", "ExecStart"
        ])["output"]
    }


# Системные службы

SERVICES = [
    "klipper",
    "klipper_mcu",
    "moonraker",
    "nginx",
    "makerbase-client",
    "makerbase-webcam",
    "makerbase-wlan0",
    "makerbase-time-monitor",
    "makerbase-byid",
    "makerbase-net-mods",
    "KlipperScreen",
    "xrdp",
    "x4-manager"
]


def services():
    result = {}

    for service in SERVICES:
        data = run([
            "systemctl", "show", service,
            "-p", "ActiveState",
            "-p", "SubState",
            "-p", "UnitFileState",
            "-p", "MainPID",
            "-p", "MemoryCurrent",
            "-p", "CPUUsageNSec",
            "-p", "NRestarts"
        ])

        result[service] = dict(
            line.split("=", 1)
            for line in data["output"].splitlines()
            if "=" in line
        )

    return result


# Журналы текущей загрузки

def logs():
    return {
        "errors": run([
            "journalctl", "-b", "-p", "err",
            "-n", "50", "--no-pager"
        ]),
        "kernel": run([
            "journalctl", "-k", "-b", "-p", "warning",
            "-n", "50", "--no-pager"
        ]),
        "failed_services": run([
            "systemctl", "--failed", "--no-pager"
        ]),
        "disk_usage": run([
            "journalctl", "--disk-usage"
        ])
    }


# Полный диагностический отчёт

def full():
    return {
        "cpu": cpu(),
        "temperatures": temperatures(),
        "emmc": emmc(),
        "memory": memory(),
        "network": network(),
        "mcu": mcu(),
        "software": software(),
        "services": services(),
        "logs": logs()
    }
