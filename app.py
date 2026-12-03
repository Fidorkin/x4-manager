import os
import glob
import socket
import platform
import subprocess
import time
import json
import urllib.request
from pathlib import Path

import psutil
from flask import Flask, jsonify, render_template

app = Flask(__name__)

VERSION = "0.4.0"

SERVICES = [
    "klipper",
    "moonraker",
    "nginx",
    "makerbase-client",
    "makerbase-webcam",
    "makerbase-wlan0",
    "makerbase-time-monitor",
    "KlipperScreen",
    "xrdp",
    "x4-manager"
]


def read_file(path, default="Unknown"):
    try:
        return Path(path).read_text().strip().replace("\x00", "")
    except Exception:
        return default


def command(args):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=3
        )
        return result.stdout.strip()
    except Exception:
        return "Unknown"


def get_temperature():
    for path in sorted(glob.glob(
        "/sys/class/thermal/thermal_zone*/temp"
    )):
        try:
            value = float(read_file(path)) / 1000
            return round(value, 1)
        except Exception:
            pass
    return None


def get_services():
    result = {}
    for service in SERVICES:
        result[service] = command([
            "systemctl", "is-active", service
        ])
    return result


def get_moonraker():
    try:
        url = "http://127.0.0.1:7125/printer/info"
        with urllib.request.urlopen(url, timeout=2) as response:
            return json.load(response)["result"]
    except Exception:
        return {"state": "unavailable"}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/system")
def system_info():

    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    swap = psutil.swap_memory()

    os_info = platform.freedesktop_os_release()

    return jsonify({
        "version": VERSION,
        "hostname": socket.gethostname(),
        "ip": command(["hostname", "-I"]),
        "os": os_info.get("PRETTY_NAME", "Unknown"),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "board": read_file("/proc/device-tree/model"),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "cpu_cores": psutil.cpu_count(),
        "temperature": get_temperature(),
        "uptime": int(time.time() - psutil.boot_time()),
        "memory": {
            "total": round(memory.total / 1048576),
            "available": round(memory.available / 1048576),
            "percent": memory.percent
        },
        "disk": {
            "total": round(disk.total / 1073741824, 2),
            "used": round(disk.used / 1073741824, 2),
            "free": round(disk.free / 1073741824, 2),
            "percent": disk.percent
        },
        "swap": {
            "total": round(swap.total / 1048576),
            "used": round(swap.used / 1048576)
        },
        "mcu": [
            {
                "id": os.path.basename(path),
                "device": os.path.realpath(path)
            }
            for path in glob.glob("/dev/serial/by-id/*")
        ],
        "services": get_services(),
        "klipper": get_moonraker()
    })



from modules import diagnostics

DIAGNOSTIC_SECTIONS = {
    "cpu": diagnostics.cpu,
    "temperatures": diagnostics.temperatures,
    "emmc": diagnostics.emmc,
    "memory": diagnostics.memory,
    "network": diagnostics.network,
    "mcu": diagnostics.mcu,
    "software": diagnostics.software,
    "services": diagnostics.services
}


@app.route("/diagnostics")
def diagnostics_page():
    return render_template("diagnostics.html")


@app.route("/api/diagnostics/<section>")
def diagnostics_api(section):
    function = DIAGNOSTIC_SECTIONS.get(section)

    if function is None:
        return jsonify({"error": "Unknown section"}), 404

    try:
        return jsonify(function())
    except Exception:
        app.logger.exception("Diagnostics failed")
        return jsonify({"error": "Diagnostics failed"}), 500


from modules.auth import init_auth
init_auth(app)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8081)
