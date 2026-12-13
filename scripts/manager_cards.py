"""Install the X4 card runtime alongside the validated home installer payload."""
import base64
import getpass
import gzip
import hmac
import ipaddress
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from urllib.parse import urlencode

API = "https://x4-api.fidorkin.workers.dev/v1/manager-cards"
CORE = "0.1.2-dev"
ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "manager-cards.json"
LOCK = threading.Lock()
REPAIR_LOCK = threading.Lock()
UNINSTALL_LOCK = threading.Lock()
last_sync = 0


def fetch_ipv4(url):
    curl = shutil.which("curl")
    if not curl:
        raise OSError("curl is unavailable for the IPv4 catalog retry")
    with subprocess.Popen(
        [curl, "-q", "--ipv4", "--silent", "--show-error", "--fail",
         "--proto", "=https", "--connect-timeout", "8", "--max-time", "12",
         "--write-out", "\n%{http_code}", url],
        stdout=subprocess.PIPE,
    ) as process:
        raw = process.stdout.read(262150)
        if len(raw) >= 262150:
            process.kill()
            raise ValueError("catalog size")
        status = process.wait()
    body, _, code = raw.rpartition(b"\n")
    if status or code != b"200":
        raise OSError("IPv4 catalog request failed (curl {}, HTTP {})".format(
            status, code.decode("ascii", "replace")))
    return body


def fetch(**query):
    url = API + "?" + urlencode(dict(query, format=3))
    try:
        with urlopen(url, timeout=12) as response:
            if response.url.split("?")[0] != API:
                raise ValueError("unexpected URL")
            raw = response.read(262145)
    except HTTPError:
        raise
    except (URLError, TimeoutError):
        raw = fetch_ipv4(url)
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
    if (item["id"] != key or item["core"] != CORE or item["schema"] not in (1, 2)
            or item["version"] != entry["version"]
            or hashlib.sha256(raw).hexdigest() != entry["sha256"]):
        raise ValueError("incompatible or damaged card")
    if item["schema"] == 2 and (item["module"] not in ("home", "system", "equipment", "development")
            or item.get("action") not in (None, "repair-xrdp-log")
            or not all(isinstance(item["description"].get(lang), str) for lang in ("ru", "en"))):
        raise ValueError("unsupported card behavior")
    if "view" in item:
        view = item["view"]
        if (item["schema"] != 2 or not isinstance(view, str)
                or not 0 < len(view.encode("utf-8")) <= 49152):
            raise ValueError("unsupported extension view")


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
        if not server_enabled():
            if install:
                raise PermissionError("server_disabled")
            return dict(state, online=False, server_enabled=False)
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
                return dict(state, online=False, server_enabled=True)
        if install:
            key = install["id"]
            if install["revision"] != state["revision"]:
                raise ValueError("catalog changed")
            entry = state["catalog"][key]
            item = fetch(id=key, revision=state["revision"])
            check_package(item, key, entry)
            state["items"][key] = item
            save(STATE, state)
        return dict(state, online=True, server_enabled=True)


def service(name):
    try:
        return subprocess.check_output(["systemctl", "is-active", name], timeout=2).decode().strip()
    except (OSError, subprocess.SubprocessError):
        return "—"


MAINTENANCE_HELPER = "#!/usr/bin/python3\nimport ipaddress\nimport json\nimport os\nfrom pathlib import Path\nimport shutil\nimport stat\nimport subprocess\nimport sys\n\nROOT = Path(\"/home/mks/x4-manager\")\nHELPER = \"/usr/local/sbin/x4-manager-maintenance\"\nRULE = Path(\"/var/lib/x4-manager-local/ufw.json\")\nUNIT = \"x4-manager-home.service\"\n\n\ndef run(*args, **kwargs):\n    return subprocess.run(args, check=True, **kwargs)\n\n\ndef firewall():\n    ufw = shutil.which(\"ufw\")\n    if not ufw or RULE.exists():\n        return\n    status = run(ufw, \"status\", stdout=subprocess.PIPE, text=True,\n                 env=dict(os.environ, LC_ALL=\"C\")).stdout\n    if \"Status: active\" not in status:\n        return\n    route = run(\"ip\", \"-j\", \"-4\", \"route\", \"get\", \"192.0.2.1\",\n                stdout=subprocess.PIPE, text=True)\n    choice = json.loads(route.stdout)[0]\n    dev, ip = choice[\"dev\"], choice[\"prefsrc\"]\n    if dev == \"lo\" or not ipaddress.ip_address(ip).is_private:\n        raise ValueError(\"No private IPv4 interface\")\n    interfaces = run(\"ip\", \"-j\", \"-4\", \"addr\", \"show\", \"dev\", dev,\n                     stdout=subprocess.PIPE, text=True)\n    mask = next(row[\"prefixlen\"] for interface in json.loads(interfaces.stdout)\n                for row in interface[\"addr_info\"] if row[\"local\"] == ip)\n    network = str(ipaddress.ip_network(\"{}/{}\".format(ip, mask), strict=False))\n    args = [\"in\", \"on\", dev, \"proto\", \"tcp\", \"from\", network, \"to\", \"any\", \"port\", \"8088\"]\n    output = run(ufw, \"allow\", *args, stdout=subprocess.PIPE, text=True,\n                 env=dict(os.environ, LC_ALL=\"C\")).stdout\n    print(output, end=\"\")\n    if \"Rule added\" in output:\n        RULE.parent.mkdir(mode=0o700, exist_ok=True)\n        RULE.write_text(json.dumps(args))\n\n\ndef remove(path):\n    if path.is_symlink() or path.is_file():\n        path.unlink()\n    elif path.is_dir():\n        run(\"rm\", \"-rf\", \"--one-file-system\", \"--\", str(path))\n\n\ndef cleanup(mask):\n    if ROOT.resolve() != ROOT or ROOT.stat().st_uid != ROOT.parent.stat().st_uid:\n        raise ValueError(\"Unexpected Manager workspace\")\n    if mask & 2:\n        remove(ROOT.with_name(\"x4-manager-downloads\"))\n        for path in ROOT.iterdir():\n            if path.name.startswith(\"x4-manager-test-install-kit-\"):\n                remove(path)\n    if mask & 4:\n        for path in ROOT.glob(\".app-backup.*\"):\n            remove(path)\n    if mask & 1:\n        run(\"systemctl\", \"disable\", \"--now\", UNIT)\n        Path(\"/etc/systemd/system\", UNIT).unlink()\n        run(\"systemctl\", \"daemon-reload\")\n        result = subprocess.run([\"pkill\", \"-TERM\", \"-u\", \"mks\", \"-f\",\n                                 r\"^(/usr/bin/)?python3(\\.[0-9]+)?( -B)? /home/mks/x4-manager/app/core/api_server\\.py([[:space:]]|$)\"])\n        if result.returncode not in (0, 1):\n            raise RuntimeError(\"Could not stop manual Manager process\")\n        remove(ROOT / \"app\")\n        if RULE.exists():\n            run(\"ufw\", \"--force\", \"delete\", \"allow\", *json.loads(RULE.read_text()))\n            RULE.unlink()\n            RULE.parent.rmdir()\n    if mask & 1:\n        Path(\"/etc/sudoers.d/x4-manager-maintenance\").unlink()\n        Path(HELPER).unlink()\n        if not any(ROOT.iterdir()):\n            ROOT.rmdir()\n\n\nRDP_SCRIPT = 'set -eu\\ngrep -Eq \\'^VERSION_ID=\"?10\"?$\\' /etc/os-release\\ntest \"$(findmnt -n -o SOURCE -T /var/log)\" = /dev/zram1\\ntest \"$(systemctl show -p User --value xrdp)\" = xrdp\\ntest \"$(systemctl show -p Group --value xrdp)\" = xrdp\\ntest ! -e /var/log/xrdp.log && test ! -L /var/log/xrdp.log || { echo \\'XRDP log exists; check journalctl -u xrdp.\\' >&2; exit 1; }\\nif systemctl is-active --quiet xrdp; then exit 1; fi\\ninstall -d /etc/systemd/system/xrdp.service.d\\nsh -c \\'set -C; umask 022; cat > /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf\\' <<\\'X4XRDP\\'\\n[Unit]\\nAfter=armbian-zram-config.service armbian-ramlog.service\\nRequiresMountsFor=/var/log\\n\\n[Service]\\nExecStartPre=+/bin/sh -c \\'echo \"f /var/log/xrdp.log 0640 xrdp xrdp - -\" | /usr/bin/systemd-tmpfiles --create -\\'\\nX4XRDP\\nrollback() {\\n  rm -f /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf\\n  systemctl daemon-reload\\n}\\ntrap rollback EXIT\\nsystemctl daemon-reload\\nsystemctl restart xrdp\\nsleep 3\\nsystemctl is-active xrdp\\nss -H -ltn \\'( sport = :3389 )\\' | grep LISTEN\\ntrap - EXIT\\n'\n\naction = sys.argv[1]\nif action == \"firewall\" and len(sys.argv) == 2:\n    try:\n        firewall()\n    except (OSError, ValueError, KeyError, IndexError, StopIteration, subprocess.SubprocessError) as error:\n        print(\"Manager port 8088: check local UFW rule ({})\".format(error), file=sys.stderr)\nelif action in (\"uninstall\", \"apply\") and len(sys.argv) == 3 and sys.argv[2] in \"1 2 3 4 5 6 7\".split():\n    if action == \"uninstall\":\n        run(\"systemd-run\", \"--unit=x4-manager-uninstall\", \"--collect\",\n            \"--on-active=4s\", HELPER, \"apply\", sys.argv[2])\n    else:\n        cleanup(int(sys.argv[2]))\nelif action == \"repair-rdp\" and len(sys.argv) == 2:\n    run(\"/bin/bash\", \"-c\", RDP_SCRIPT)\nelse:\n    raise SystemExit(2)\n"
MAINTENANCE_BIN = "/usr/local/sbin/x4-manager-maintenance"
CHALLENGES = {}
SECURITY_LOCK = threading.Lock()
PASSWORD_FILE = STATE.parent / ".maintenance-password"
MODE_FILE = STATE.parent / ".server-mode"
UNINSTALL_CLIENT = STATE.parent / ".uninstall-client"


def server_enabled():
    return not MODE_FILE.is_file() or MODE_FILE.read_text() != "offline"


def configure_maintenance():
    peer = os.environ.get("SSH_CONNECTION", "").split()
    try:
        client = str(ipaddress.IPv4Address(peer[0])) if peer else "127.0.0.1"
    except ValueError:
        client = "127.0.0.1"
    save(UNINSTALL_CLIENT, {"address":client})
    if not PASSWORD_FILE.is_file():
        password = getpass.getpass("Пароль обслуживания Manager (мин. 12 символов, Enter — пропустить): ")
        while password and len(password) < 12:
            password = getpass.getpass("Нужно минимум 12 символов. Пароль обслуживания: ")
        if password:
            while password != getpass.getpass("Повтори пароль обслуживания: "):
                password = getpass.getpass("Пароли не совпали. Введи новый пароль (мин. 12 символов): ")
                if len(password) < 12:
                    raise SystemExit("Пароль обслуживания должен содержать минимум 12 символов.")
            salt = secrets.token_hex(16)
            key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 4096)
            save(PASSWORD_FILE, {"salt":salt, "key":key.hex()})
    with tempfile.TemporaryDirectory() as temporary:
        helper = Path(temporary) / "helper"
        helper.write_text(MAINTENANCE_HELPER)
        sudoers = Path(temporary) / "sudoers"
        commands = [MAINTENANCE_BIN + " uninstall " + str(mask) for mask in range(1,8)]
        if PASSWORD_FILE.is_file():
            commands.append(MAINTENANCE_BIN + " repair-rdp")
        sudoers.write_text("mks ALL=(root) NOPASSWD: " + ", ".join(commands) + "\n")
        subprocess.run(["sudo", "install", "-o", "root", "-g", "root", "-m", "0755",
                        str(helper), MAINTENANCE_BIN], check=True)
        subprocess.run(["sudo", "/usr/sbin/visudo", "-cf", str(sudoers)], check=True)
        subprocess.run(["sudo", "install", "-o", "root", "-g", "root", "-m", "0440",
                        str(sudoers), "/etc/sudoers.d/x4-manager-maintenance"], check=True)
        subprocess.run(["sudo", MAINTENANCE_BIN, "firewall"], check=True)


def maintenance_challenge(address):
    if not PASSWORD_FILE.is_file():
        raise PermissionError("maintenance_password_missing")
    with SECURITY_LOCK:
        now = time.monotonic()
        for nonce, (_, expires) in list(CHALLENGES.items()):
            if expires <= now or len(CHALLENGES) >= 128:
                del CHALLENGES[nonce]
        nonce = secrets.token_hex(24)
        CHALLENGES[nonce] = (address, now + 60)
    return {"nonce":nonce, "salt":json.loads(PASSWORD_FILE.read_text())["salt"]}


def verify_maintenance(address, body, action, mask):
    with SECURITY_LOCK:
        nonce = body.get("nonce")
        proof = body.get("proof")
        if not isinstance(nonce, str) or not isinstance(proof, str):
            raise PermissionError("invalid_maintenance_password")
        stored = CHALLENGES.pop(nonce, None)
        if not stored or stored[0] != address or stored[1] < time.monotonic():
            raise PermissionError("invalid_maintenance_password")
        key = bytes.fromhex(json.loads(PASSWORD_FILE.read_text())["key"])
        message = "{}:{}:{}".format(nonce, action, mask)
        expected = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, proof):
            raise PermissionError("invalid_maintenance_password")


def check_uninstall_client(handler):
    local, port = handler.connection.getsockname()[:2]
    host = "{}:{}".format(local, port)
    if (handler.headers.get("Host") != host
            or handler.headers.get("Origin") != "http://" + host):
        raise PermissionError("uninstall_direct_address_required")
    try:
        allowed = json.loads(UNINSTALL_CLIENT.read_text())["address"]
    except FileNotFoundError:
        raise PermissionError("uninstall_client_missing")
    if handler.client_address[0] != allowed:
        raise PermissionError("uninstall_client_not_allowed")


def handle(handler, install=False):
    try:
        body = None
        if install:
            size = int(handler.headers.get("Content-Length", "0"))
            if (not 0 < size <= 512 or handler.headers.get("X-X4-Action") not in ("install", "repair-rdp", "uninstall", "maintenance-challenge", "server-mode")
                    or handler.headers.get("Origin") != "http://" + handler.headers.get("Host", "")):
                return handler._send_json(403, {"error":"invalid_request"})
            body = json.loads(handler.rfile.read(size))
            if not isinstance(body, dict) or not body:
                raise ValueError("missing action")
            action = handler.headers.get("X-X4-Action")
            if action == "maintenance-challenge":
                return handler._send_json(200, maintenance_challenge(handler.client_address[0]))
            if action == "server-mode":
                if type(body.get("enabled")) is not bool:
                    raise ValueError("invalid_mode")
                with LOCK:
                    if body["enabled"]:
                        if MODE_FILE.exists():
                            MODE_FILE.unlink()
                    else:
                        MODE_FILE.write_text("offline")
                return handler._send_json(200, {"server_enabled":body["enabled"]})
            if action in ("repair-rdp", "uninstall"):
                mask = body.get("mask", 0)
                if action == "uninstall" and (type(mask) is not int or not 1 <= mask <= 7):
                    raise ValueError("invalid_selection")
                if action == "repair-rdp":
                    verify_maintenance(handler.client_address[0], body, action, mask)
                    data = sync()
                    item = data["items"].get("system-rdp", {})
                    if "system-rdp" not in data["catalog"] or item.get("action") != "repair-xrdp-log":
                        raise ValueError("extension_disabled")
                else:
                    check_uninstall_client(handler)
                command = ["sudo", "-n", MAINTENANCE_BIN, action]
                if action == "uninstall":
                    command.append(str(mask))
                with REPAIR_LOCK if action == "repair-rdp" else UNINSTALL_LOCK:
                    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            timeout=50, text=True)
                return handler._send_json(200, {"ok":result.returncode == 0, "output":result.stdout[-3000:]})
        data = sync(body)
        info = os.statvfs("/")
        values = {
            "address": handler.connection.getsockname()[0],
            "os": os_release(), "architecture": os.uname().machine,
            "pythonEnv": str(Path(sys.executable).parent),
            "python": sys.executable, "kernel": os.uname().release,
            "memory": str(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1048576) + " MiB",
            "storage": "{:.1%}".format(1 - info.f_bfree / max(info.f_blocks, 1))
        }
        for key, unit in [("xrdp","xrdp"),("klipper","klipper"),("screen","makerbase-client"),("moonraker","moonraker")]:
            if any(key in data["items"][i]["fields"] for i in data["catalog"] if i in data["items"]):
                values[key] = service(unit)
        handler._send_json(200, dict(data, values=values))
    except PermissionError as err:
        handler._send_json(403, {"error":str(err)})
    except subprocess.TimeoutExpired:
        handler._send_json(504, {"error":"repair_timeout"})
    except (KeyError, OSError, TypeError, ValueError):
        handler._send_json(409, {"error":"card_sync_failed"})


def serve_view(handler, key):
    with LOCK:
        state = json.loads(STATE.read_text())
    view = state["items"].get(key, {}).get("view")
    if key not in state["catalog"] or not view:
        return handler._send_json(404, {"error":"view_unavailable"})
    content = view.encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(content)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Security-Policy",
                        "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
                        "style-src 'unsafe-inline'; img-src data:; form-action 'none'; "
                        "base-uri 'none'; frame-ancestors 'self'")
    handler.end_headers()
    handler.wfile.write(content)


def os_release():
    for line in Path("/etc/os-release").read_text().splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip('"')
    return "Linux"


def install_runtime(app, bundle, previous_path=None):
    check_catalog(bundle)
    if set(bundle["items"]) != set(bundle["catalog"]):
        raise ValueError("incomplete kit")
    for key, item in bundle["items"].items():
        check_package(item, key, bundle["catalog"][key])
    core = app / "core"
    server = core / "api_server.py"
    source = server.read_text()
    web = core / "web"
    design = json.loads(gzip.decompress(base64.b64decode(RELEASE_DESIGN)).decode("utf-8"))
    html = design["index.html"]
    if json.loads((core / "build_info.json").read_text())["core_version"] != CORE:
        raise ValueError("incompatible core")
    builtin = {key for key, item in bundle["items"].items() if item["schema"] == 1}
    if not builtin.issubset(set(re.findall('data-order-id="([^"]+)"', html))):
        raise ValueError("missing renderer")
    if previous_path and previous_path.is_file():
        previous = json.loads(previous_path.read_text())
        check_catalog(previous)
        if previous["revision"] > bundle["revision"]:
            raise ValueError("older catalog snapshot")
        for key, item in previous["items"].items():
            bundle["items"].setdefault(key, item)
        for name in (".maintenance-password", ".server-mode"):
            old = previous_path.parent / name
            if old.is_file():
                shutil.copyfile(str(old), str(app / name))
                (app / name).chmod(0o600)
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
    if "manager_cards.serve_view" not in source:
        source = source.replace("        parsed_url = urlsplit(self.path)", """        if re.fullmatch(r"/extension-view/[a-z0-9-]{1,80}", self.path):
            return manager_cards.serve_view(self, self.path.rsplit("/", 1)[1])
        parsed_url = urlsplit(self.path)""", 1)
    compile(source, str(server), "exec")
    shutil.copyfile(str(ROOT / "manager_cards.py"), str(core / "manager_cards.py"))
    (web / "index.html").write_text(html, encoding="utf-8")
    (web / "app.css").write_text(design["app.css"], encoding="utf-8")
    (web / "app.js").write_text("window.X4PublishedLayout = " + json.dumps(bundle.get("layout", {})) + ";\n"
                                + design["app.js"] + "\n" + (ROOT / "manager_cards.js").read_text(),
                                encoding="utf-8")
    save(app / "manager-cards.json", bundle)
    server.write_text(source)


# Versioned workspace assets from the development preview.
RELEASE_DESIGN = (
    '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'
    'kKGfU3f+D2+QkF8v8wEA'
)


if __name__ == "__main__":
    if sys.argv[1] == "configure-maintenance":
        configure_maintenance()
    elif sys.argv[1] == "download":
        package = fetch(kit=1)
        check_catalog(package)
        save(ROOT / "kit.json", package)
    elif sys.argv[1] == "install":
        previous_path = Path(sys.argv[3]) if len(sys.argv) > 3 else None
        install_runtime(Path(sys.argv[2]), json.loads((ROOT / "kit.json").read_text()), previous_path)
