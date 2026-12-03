"""Read-only inventory of firmware and display services."""
import subprocess
from pathlib import Path
from urllib.parse import urlencode

from modules import hardware

DISPLAY_SERVICES = ("makerbase-client", "KlipperScreen", "lightdm",
                    "makerbase-webcam", "makerbase-time-monitor")
DRM = Path("/sys/class/drm")
GRAPHICS = Path("/sys/class/graphics")
# These are service names, not claims about physical display type.


def firmware():
    info = hardware.moonraker("/printer/info")
    objects = hardware.moonraker("/printer/objects/list").get("objects", [])
    if not isinstance(objects, list):
        objects = []
    names = sorted({n for n in objects if isinstance(n, str) and len(n) <= 128
                    and (n == "mcu" or n.startswith("mcu "))})[:24]
    data = hardware.moonraker("/printer/objects/query?" + urlencode({n: "" for n in names})) if names else {}
    status = data.get("status", {})
    if not isinstance(status, dict):
        status = {}
    controllers = []
    for name in names:
        value = status.get(name, {})
        if not isinstance(value, dict):
            value = {}
        constants = value.get("mcu_constants", {})
        if not isinstance(constants, dict):
            constants = {}
        controllers.append({"name": name, "version": value.get("mcu_version"),
                            "type": constants.get("MCU"), "clock": constants.get("CLOCK_FREQ"),
                            "build": value.get("mcu_build_versions")})
    return {"klipper_version": info.get("software_version"), "state": info.get("state", "unavailable"),
            "controllers": controllers, "devices": hardware.inventory(),
            "flash_available": False}


def service_state(name):
    try:
        result = subprocess.run(["systemctl", "show", name, "-p", "LoadState",
                                 "-p", "ActiveState", "-p", "SubState", "-p", "UnitFileState"],
                                capture_output=True, text=True, timeout=2, check=False)
        if result.returncode:
            return {}
        allowed = {"LoadState", "ActiveState", "SubState", "UnitFileState"}
        return {key: value for line in result.stdout.splitlines() if "=" in line
                for key, value in [line.split("=", 1)] if key in allowed}
    except (OSError, subprocess.SubprocessError):
        return {}


def display():
    services = [{"name": name, **service_state(name)} for name in DISPLAY_SERVICES]
    connectors, framebuffers = [], []
    for path in sorted(DRM.glob("card*-*"))[:32]:
        state = hardware.read_text(path / "status")
        if state:
            connectors.append({"name": path.name, "status": state,
                               "modes": hardware.read_text(path / "modes")})
    for path in sorted(GRAPHICS.glob("fb[0-9]*"))[:16]:
        framebuffers.append({"name": path.name, "driver": hardware.read_text(path / "name"),
                             "size": hardware.read_text(path / "virtual_size")})
    return {"services": services, "connectors": connectors,
            "framebuffers": framebuffers, "replace_available": False}
