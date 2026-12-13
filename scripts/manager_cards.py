"""Install the X4 card runtime alongside the validated home installer payload."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import urlopen
from urllib.parse import urlencode

API = "https://x4-api.fidorkin.workers.dev/v1/manager-cards"
CORE = "0.1.2-dev"
ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "manager-cards.json"
LOCK = threading.Lock()
last_sync = 0


def fetch(**query):
    with urlopen(API + "?" + urlencode(query), timeout=12) as response:
        if response.url.split("?")[0] != API:
            raise ValueError("unexpected URL")
        raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("catalog size")
        return json.loads(raw.decode("utf-8"))


def check_catalog(data):
    if data["core"] != CORE or not isinstance(data["revision"], int):
        raise ValueError("incompatible kit")
    for key, entry in data["catalog"].items():
        if not re.fullmatch("[a-z0-9-]{1,80}", key) or not re.fullmatch("[0-9a-f]{64}", entry["sha256"]):
            raise ValueError("invalid catalog")


def check_package(item, key, entry):
    raw = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode()
    if (item["id"] != key or item["core"] != CORE or item["schema"] != 1
            or item["version"] != entry["version"]
            or hashlib.sha256(raw).hexdigest() != entry["sha256"]):
        raise ValueError("incompatible or damaged card")


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=str(path.parent), delete=False) as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, str(path))


def sync(install=None):
    global last_sync
    with LOCK:
        state = json.loads(STATE.read_text())
        if install or time.monotonic() - last_sync >= 25 or not last_sync:
            try:
                latest = fetch()
                check_catalog(latest)
                if latest["revision"] < state["revision"]:
                    raise ValueError("stale revision")
                changed = latest["revision"] != state["revision"]
                state["revision"] = latest["revision"]
                state["catalog"] = latest["catalog"]
                if changed:
                    save(STATE, state)
                last_sync = time.monotonic()
            except (OSError, ValueError, KeyError, TypeError):
                if install:
                    raise
                return dict(state, online=False)
        if install:
            key = install["id"]
            if install["revision"] != state["revision"]:
                raise ValueError("catalog changed")
            entry = state["catalog"][key]
            item = fetch(id=key, revision=state["revision"])
            check_package(item, key, entry)
            state["items"][key] = item
            save(STATE, state)
        return dict(state, online=True)


def service(name):
    try:
        return subprocess.check_output(["systemctl", "is-active", name], timeout=2).decode().strip()
    except (OSError, subprocess.SubprocessError):
        return "—"


def handle(handler, install=False):
    try:
        body = None
        if install:
            size = int(handler.headers.get("Content-Length", "0"))
            if (not 0 < size <= 512 or handler.headers.get("X-X4-Action") != "install"
                    or handler.headers.get("Origin") != "http://" + handler.headers.get("Host", "")):
                return handler._send_json(403, {"error":"invalid_request"})
            body = json.loads(handler.rfile.read(size))
            if not isinstance(body, dict) or not body:
                raise ValueError("missing action")
        data = sync(body)
        info = os.statvfs("/")
        values = {
            "address": handler.connection.getsockname()[0],
            "os": os_release(), "architecture": os.uname().machine,
            "python": sys.executable, "kernel": os.uname().release,
            "memory": str(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1048576) + " MiB",
            "storage": "{:.1%}".format(1 - info.f_bfree / max(info.f_blocks, 1))
        }
        for key, unit in [("klipper","klipper"),("screen","makerbase-client"),("moonraker","moonraker")]:
            if any(key in data["items"][i]["fields"] for i in data["catalog"] if i in data["items"]):
                values[key] = service(unit)
        handler._send_json(200, dict(data, values=values))
    except (KeyError, OSError, TypeError, ValueError):
        handler._send_json(409, {"error":"card_sync_failed"})


def os_release():
    for line in Path("/etc/os-release").read_text().splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip('"')
    return "Linux"


def install_runtime(app, bundle):
    check_catalog(bundle)
    if set(bundle["items"]) != set(bundle["catalog"]):
        raise ValueError("incomplete kit")
    for key, item in bundle["items"].items():
        check_package(item, key, bundle["catalog"][key])
    core = app / "core"
    server = core / "api_server.py"
    source = server.read_text()
    web = core / "web"
    html = (web / "index.html").read_text()
    if json.loads((core / "build_info.json").read_text())["core_version"] != CORE:
        raise ValueError("incompatible core")
    if not set(bundle["items"]).issubset(set(re.findall('data-order-id="([^"]+)"', html))):
        raise ValueError("missing renderer")
    if "import manager_cards" not in source:
        if "    do_POST = _method_not_allowed" not in source or "    def do_GET(self)" not in source:
            raise ValueError("unknown server version")
        source = source.replace("import argparse", "import argparse\nimport manager_cards", 1)
        source = source.replace("    do_POST = _method_not_allowed", """    def do_POST(self):
        if self.path == '/api/manager-cards':
            return manager_cards.handle(self, True)
        return self._method_not_allowed()
""")
        source = source.replace("        parsed_url = urlsplit(self.path)", """        if self.path == '/api/manager-cards':
            return manager_cards.handle(self)
        parsed_url = urlsplit(self.path)""", 1)
    compile(source, str(server), "exec")
    shutil.copyfile(str(ROOT / "manager_cards.py"), str(core / "manager_cards.py"))
    js = web / "app.js"
    original = web / "app.base.js"
    if not original.exists():
        shutil.copyfile(str(js), str(original))
    js.write_text(original.read_text() + "\n" + (ROOT / "manager_cards.js").read_text())
    save(app / "manager-cards.json", bundle)
    server.write_text(source)


if __name__ == "__main__":
    if sys.argv[1] == "download":
        package = fetch(kit=1)
        check_catalog(package)
        save(ROOT / "kit.json", package)
    elif sys.argv[1] == "install":
        install_runtime(Path(sys.argv[2]), json.loads((ROOT / "kit.json").read_text()))
