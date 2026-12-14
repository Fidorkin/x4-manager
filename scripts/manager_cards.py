"""Install the X4 card runtime alongside the validated home installer payload."""
import base64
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


# Physical parent selects the module. IDs and preferences survive relocation.
MODULES = ("home", "system", "equipment", "development")
LANGUAGES = ("ru", "en")
ID = re.compile(r"[a-z0-9-]{1,80}")


def catalog_state(data):
    return {key: value for key, value in data.items() if key not in ("items", "issues")}


def read_json(path):
    if path.is_symlink() or path.stat().st_size > 1048576:
        raise ValueError("Invalid extension file: " + path.name)
    return json.loads(path.read_text(encoding="utf-8"))


def folders(app, issues=None):
    base = app / "modules"
    if base.is_symlink():
        raise ValueError("Invalid modules directory")
    result = {}
    duplicates = set()
    for module in MODULES:
        root = base / module
        if root.is_symlink():
            raise ValueError("Invalid module: " + module)
        if not root.is_dir():
            continue
        for path in sorted(root.iterdir()):
            if path.name.startswith(".") or not path.is_dir() or not (path / "extension.json").exists():
                continue
            if path.is_symlink() or not ID.fullmatch(path.name):
                raise ValueError("Invalid extension directory: " + path.name)
            if path.name in result or path.name in duplicates:
                if issues is None:
                    raise ValueError("Duplicate extension: " + path.name)
                issues.append(path.name)
                duplicates.add(path.name)
                result.pop(path.name, None)
                continue
            result[path.name] = path
    return result


def read_extension(path):
    item = read_json(path / "extension.json")
    if item["id"] != path.name or item["schema"] not in (1, 2):
        raise ValueError("Extension identity mismatch: " + path.name)
    item["module"] = path.parent.name
    if (path / "locales").is_symlink():
        raise ValueError("Invalid translations directory")
    item["locales"] = {}
    for lang in LANGUAGES:
        locale = read_json(path / "locales" / (lang + ".json"))
        item["locales"][lang] = locale
        item[lang] = locale["title"]
        if item["schema"] == 2:
            item.setdefault("description", {})[lang] = locale["description"]
    view = path / "view.html"
    if view.is_file():
        if view.is_symlink() or view.stat().st_size > 49152:
            raise ValueError("Invalid extension view")
        item["view"] = view.read_text(encoding="utf-8")
    return item


def builtin_parts(folder):
    parts = {}
    for name, digest in BUILTIN_HASHES.get(folder.name, {}).items():
        asset = folder / name
        if asset.is_symlink() or asset.stat().st_size > 262144:
            raise ValueError("Invalid built-in asset: " + folder.name)
        content = asset.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("Invalid built-in checksum: " + folder.name)
        parts[name] = content.decode("utf-8")
    return parts


def installed_state(path):
    data = read_json(path)
    if "items" not in data:
        issues = []
        data["items"] = {}
        for key, folder in folders(path.parent, issues).items():
            try:
                builtin_parts(folder)
                data["items"][key] = read_extension(folder)
            except (OSError, KeyError, ValueError, TypeError):
                issues.append(key)
        if issues:
            data["issues"] = sorted(set(issues))
    return data


def write_extension(app, item, assets, previous=None):
    key = item["id"]
    module = previous.parent.name if previous else item.get("module", key.split("-", 1)[0])
    if module not in MODULES or not ID.fullmatch(key):
        raise ValueError("Unknown extension destination")
    root = app / "modules" / module
    if root.is_symlink() or (app / "modules").is_symlink():
        raise ValueError("Unsafe module path")
    root.mkdir(exist_ok=True, parents=True)
    target = root / key
    with tempfile.TemporaryDirectory(dir=str(root), prefix=".update-") as work:
        staging = Path(work) / key
        staging.mkdir()
        (staging / "locales").mkdir()
        parts = assets.get(key, {})
        manifest = {k: v for k, v in item.items()
                    if k not in ("module", "ru", "en", "description", "view", "locales")}
        save(staging / "extension.json", manifest)
        originals = {}
        for lang in LANGUAGES:
            locale = dict(parts.get(lang, {}))
            locale["title"] = item[lang]
            if "description" in item:
                locale["description"] = item["description"][lang]
            for field in item["fields"]:
                if field in assets["_fields"]:
                    locale["field." + field] = assets["_fields"][field][lang]
            originals[lang] = dict(locale)
            if previous:
                old = read_json(previous / "locales" / (lang + ".json"))
                defaults = read_json(previous / ".defaults.json")[lang]
                for name, value in old.items():
                    if defaults.get(name) != value:
                        locale[name] = value
            save(staging / "locales" / (lang + ".json"), locale)
        if previous:
            for extra in (previous / "locales").iterdir():
                if extra.name not in ("ru.json", "en.json") and extra.is_file() and not extra.is_symlink():
                    shutil.copy2(str(extra), str(staging / "locales" / extra.name))
        save(staging / ".defaults.json", originals)
        for name in ("card.html", "client.js"):
            if name in parts:
                (staging / name).write_text(parts[name], encoding="utf-8")
        if "view" in item:
            (staging / "view.html").write_text(item["view"], encoding="utf-8")
        if previous:
            for child in previous.iterdir():
                if child.name in ("extension.json", "locales", ".defaults.json", "view.html",
                                  "card.html", "client.js"):
                    continue
                if child.is_symlink():
                    raise ValueError("Invalid extension data")
                if child.is_dir():
                    shutil.copytree(str(child), str(staging / child.name), symlinks=True)
                elif child.is_file():
                    shutil.copy2(str(child), str(staging / child.name))
        read_extension(staging)
        if target.exists():
            # Existing readers see one complete directory before or after the exchange.
            import ctypes
            libc = ctypes.CDLL(None, use_errno=True)
            if not hasattr(libc, "renameat2"):
                raise OSError("Atomic extension update unavailable")
            if libc.renameat2(-100, os.fsencode(staging), -100, os.fsencode(target), 2):
                raise OSError(ctypes.get_errno(), "Extension exchange failed")
        else:
            staging.rename(target)


def assets_for_install():
    return json.loads(gzip.decompress(base64.b64decode(RELEASE_DESIGN)))["extensions"]


def install_modules(app, bundle, previous_path, assets):
    old = {}
    if previous_path and previous_path.is_file():
        old = folders(previous_path.parent)
    for module in MODULES:
        (app / "modules" / module).mkdir(parents=True, exist_ok=True)
    for key, item in bundle["items"].items():
        if key != item["id"]:
            raise ValueError("Extension id mismatch")
        write_extension(app, item, assets, old.get(key))
    save(app / "manager-cards.json", catalog_state(bundle))


def web_asset(path):
    if path.name not in ("index.html", "app.js"):
        return path.read_bytes()
    with LOCK:
        source = path.read_text(encoding="utf-8")
        locations = folders(STATE.parent, [])
        groups = {module: [] for module in MODULES}
        translations = {}
        scripts = {}
        for key, folder in locations.items():
            try:
                item = read_extension(folder)
                parts = builtin_parts(folder)
            except (OSError, KeyError, ValueError, TypeError):
                continue
            translations[key] = item["locales"]
            template = parts.get("card.html")
            if not template:
                template = ('<article class="card" data-order-id="' + key +
                            '"><div class="card-header"><h2></h2></div>'
                            '<div class="card-body"></div></article>')
            groups[folder.parent.name].append(template)
            scripts[key] = parts.get("client.js", "")
        for module, cards in groups.items():
            source = source.replace("<!--module:" + module + "-->", "\n".join(cards))
        source = re.sub(r"/\*extension:([a-z0-9-]+)\*/",
                        lambda match: scripts.get(match[1], ""), source)
        source = source.replace("/*extension-locales*/", json.dumps(translations))
        return source.encode("utf-8")


def sync(install=None):
    global last_sync
    with LOCK:
        state = installed_state(STATE)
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
                    save(STATE, catalog_state(state))
                last_sync = time.monotonic()
            except (OSError, ValueError, KeyError, TypeError):
                if install:
                    raise
                return dict(state, online=False, server_enabled=True)
        if install:
            key = install["id"]
            if key in state.get("issues", []):
                raise ValueError("Extension folder needs attention")
            if install["revision"] != state["revision"]:
                raise ValueError("catalog changed")
            entry = state["catalog"][key]
            item = fetch(id=key, revision=state["revision"])
            check_package(item, key, entry)
            previous = folders(STATE.parent).get(key)
            write_extension(STATE.parent, item, assets_for_install(), previous)
            state = installed_state(STATE)
        return dict(state, online=True, server_enabled=True)


def service(name):
    try:
        return subprocess.check_output(["systemctl", "is-active", name], timeout=2).decode().strip()
    except (OSError, subprocess.SubprocessError):
        return "—"


MAINTENANCE_HELPER = '#!/usr/bin/python3\nimport ipaddress\nimport json\nimport os\nfrom pathlib import Path\nimport shutil\nimport stat\nimport subprocess\nimport sys\nimport time\n\nROOT = Path("/home/mks/x4-manager")\nHELPER = "/usr/local/sbin/x4-manager-maintenance"\nRULE = Path("/var/lib/x4-manager-local/ufw.json")\nUNIT = "x4-manager-home.service"\n\n\ndef run(*args, **kwargs):\n    return subprocess.run(args, check=True, **kwargs)\n\n\ndef firewall():\n    ufw = shutil.which("ufw")\n    if not ufw:\n        return\n    status = run(ufw, "status", stdout=subprocess.PIPE, text=True,\n                 env=dict(os.environ, LC_ALL="C")).stdout\n    if "Status: active" not in status:\n        return\n    for attempt in range(20):\n        sockets = run("ss", "-H", "-4", "-ltn", "sport = :8088",\n                      stdout=subprocess.PIPE, text=True, timeout=3).stdout\n        listeners = {row.split()[3].rsplit(":", 1)[0] for row in sockets.splitlines()}\n        if listeners:\n            break\n        time.sleep(1)\n    else:\n        raise ValueError("Manager is not listening on TCP port 8088")\n\n    addresses = run("ip", "-o", "-4", "addr", "show", "scope", "global",\n                    stdout=subprocess.PIPE, text=True, timeout=3).stdout\n    private_networks = tuple(ipaddress.ip_network(cidr) for cidr in\n                             ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))\n    matches = []\n    for row in addresses.splitlines():\n        _, dev, family, cidr, *_ = row.split()\n        if family != "inet" or cidr.split("/", 1)[0] not in listeners:\n            continue\n        address = ipaddress.IPv4Interface(cidr)\n        if any(address.network.subnet_of(network) for network in private_networks):\n            matches.append((dev.split("@", 1)[0], str(address.network)))\n    if len(matches) != 1:\n        raise ValueError("Could not identify the private LAN for Manager port 8088")\n    dev, network = matches[0]\n    args = ["in", "on", dev, "proto", "tcp", "from", network, "to", "any", "port", "8088"]\n    if RULE.exists() and json.loads(RULE.read_text()) == args:\n        return\n    output = run(ufw, "allow", *args, stdout=subprocess.PIPE, text=True,\n                 env=dict(os.environ, LC_ALL="C")).stdout\n    print(output, end="")\n    if RULE.exists():\n        run(ufw, "--force", "delete", "allow", *json.loads(RULE.read_text()))\n        RULE.unlink()\n    if "Rule added" in output:\n        RULE.parent.mkdir(mode=0o700, exist_ok=True)\n        RULE.write_text(json.dumps(args))\n\n\ndef remove(path):\n    if path.is_symlink() or path.is_file():\n        path.unlink()\n    elif path.is_dir():\n        run("rm", "-rf", "--one-file-system", "--", str(path))\n\n\ndef cleanup(mask):\n    if ROOT.resolve() != ROOT or ROOT.stat().st_uid != ROOT.parent.stat().st_uid:\n        raise ValueError("Unexpected Manager workspace")\n    if mask & 2:\n        remove(ROOT.with_name("x4-manager-downloads"))\n        for name in ("downloads", "installer"):\n            directory = ROOT / name\n            if directory.is_dir() and not directory.is_symlink():\n                for path in directory.glob("x4-manager-test-install-kit-*"):\n                    remove(path)\n                if not any(directory.iterdir()):\n                    directory.rmdir()\n        for path in ROOT.iterdir():\n            if path.name.startswith("x4-manager-test-install-kit-"):\n                remove(path)\n    if mask & 4:\n        backups = ROOT / "backups"\n        if backups.is_dir() and not backups.is_symlink():\n            for path in backups.glob("app-backup.*"):\n                remove(path)\n            if not any(backups.iterdir()):\n                backups.rmdir()\n        for path in ROOT.glob(".app-backup.*"):\n            remove(path)\n    if mask & 1:\n        run("systemctl", "disable", "--now", UNIT)\n        Path("/etc/systemd/system", UNIT).unlink()\n        run("systemctl", "daemon-reload")\n        result = subprocess.run(["pkill", "-TERM", "-u", "mks", "-f",\n                                 r"^(/usr/bin/)?python3(\\.[0-9]+)?( -B)? /home/mks/x4-manager/app/core/api_server\\.py([[:space:]]|$)"])\n        if result.returncode not in (0, 1):\n            raise RuntimeError("Could not stop manual Manager process")\n        remove(ROOT / "app")\n        if RULE.exists():\n            run("ufw", "--force", "delete", "allow", *json.loads(RULE.read_text()))\n            RULE.unlink()\n            RULE.parent.rmdir()\n    if mask & 1:\n        Path("/etc/sudoers.d/x4-manager-maintenance").unlink()\n        Path(HELPER).unlink()\n        if not any(ROOT.iterdir()):\n            ROOT.rmdir()\n\n\nRDP_SCRIPT = \'set -eu\\ngrep -Eq \\\'^VERSION_ID="?10"?$\\\' /etc/os-release\\ntest "$(findmnt -n -o SOURCE -T /var/log)" = /dev/zram1\\ntest "$(systemctl show -p User --value xrdp)" = xrdp\\ntest "$(systemctl show -p Group --value xrdp)" = xrdp\\ntest ! -e /var/log/xrdp.log && test ! -L /var/log/xrdp.log || { echo \\\'XRDP log exists; check journalctl -u xrdp.\\\' >&2; exit 1; }\\nif systemctl is-active --quiet xrdp; then exit 1; fi\\ninstall -d /etc/systemd/system/xrdp.service.d\\nsh -c \\\'set -C; umask 022; cat > /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf\\\' <<\\\'X4XRDP\\\'\\n[Unit]\\nAfter=armbian-zram-config.service armbian-ramlog.service\\nRequiresMountsFor=/var/log\\n\\n[Service]\\nExecStartPre=+/bin/sh -c \\\'echo "f /var/log/xrdp.log 0640 xrdp xrdp - -" | /usr/bin/systemd-tmpfiles --create -\\\'\\nX4XRDP\\nrollback() {\\n  rm -f /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf\\n  systemctl daemon-reload\\n}\\ntrap rollback EXIT\\nsystemctl daemon-reload\\nsystemctl restart xrdp\\nsleep 3\\nsystemctl is-active xrdp\\nss -H -ltn \\\'( sport = :3389 )\\\' | grep LISTEN\\ntrap - EXIT\\n\'\n\naction = sys.argv[1]\nif action == "firewall" and len(sys.argv) == 2:\n    try:\n        firewall()\n    except (OSError, ValueError, KeyError, IndexError, StopIteration, subprocess.SubprocessError) as error:\n        raise SystemExit("Manager port 8088: could not configure UFW ({})".format(error))\nelif action in ("uninstall", "apply") and len(sys.argv) == 3 and sys.argv[2] in "1 2 3 4 5 6 7".split():\n    if action == "uninstall":\n        run("systemd-run", "--unit=x4-manager-uninstall", "--collect",\n            "--on-active=4s", HELPER, "apply", sys.argv[2])\n    else:\n        cleanup(int(sys.argv[2]))\nelif action == "repair-rdp" and len(sys.argv) == 2:\n    run("/bin/bash", "-c", RDP_SCRIPT)\nelse:\n    raise SystemExit(2)\n'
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
    with tempfile.TemporaryDirectory() as temporary:
        helper = Path(temporary) / "helper"
        helper.write_text(MAINTENANCE_HELPER)
        sudoers = Path(temporary) / "sudoers"
        commands = [MAINTENANCE_BIN + " uninstall " + str(mask) for mask in range(1,8)]
        if PASSWORD_FILE.is_file():
            commands.append(MAINTENANCE_BIN + " repair-rdp")
        sudoers.write_text("mks ALL=(root) NOPASSWD: " + ", ".join(commands) + "\n")
        subprocess.run(["sudo", "-n", "install", "-o", "root", "-g", "root", "-m", "0755",
                        str(helper), MAINTENANCE_BIN], check=True)
        subprocess.run(["sudo", "-n", "/usr/sbin/visudo", "-cf", str(sudoers)], check=True)
        subprocess.run(["sudo", "-n", "install", "-o", "root", "-g", "root", "-m", "0440",
                        str(sudoers), "/etc/sudoers.d/x4-manager-maintenance"], check=True)
        subprocess.run(["sudo", "-n", MAINTENANCE_BIN, "firewall"], check=True)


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
        state = installed_state(STATE)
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
    if not builtin.issubset(set(design["extensions"])):
        raise ValueError("missing renderer")
    if previous_path and previous_path.is_file():
        previous = installed_state(previous_path)
        if previous.get("issues"):
            raise ValueError("Check extension folders: " + ", ".join(previous["issues"]))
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
    info = read_json(core / "build_info.json")
    info["installer_version"] = "0.3.0-dev"
    save(core / "build_info.json", info)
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
    source = source.replace("content = path.read_bytes()", "content = manager_cards.web_asset(path)")
    source = source.replace("except OSError:\n            self._send_json(503,",
                            "except (OSError, ValueError, KeyError, TypeError):\n            self._send_json(503,")
    compile(source, str(server), "exec")
    runtime = (ROOT / "manager_cards.py").read_text(encoding="utf-8")
    # Keep only factory card assets for offline repair and later package installs.
    factory = gzip.compress(json.dumps({"extensions": design["extensions"]}).encode(), mtime=0)
    runtime = runtime[:runtime.index("\nRELEASE_DESIGN = (")] + "\nRELEASE_DESIGN = " + repr(base64.b64encode(factory)) + "\n"
    (core / "manager_cards.py").write_text(runtime, encoding="utf-8")
    (web / "index.html").write_text(html, encoding="utf-8")
    (web / "app.css").write_text(design["app.css"], encoding="utf-8")
    (web / "app.js").write_text("window.X4PublishedLayout = " + json.dumps(bundle.get("layout", {})) + ";\n"
                                + design["app.js"] + "\n" + (ROOT / "manager_cards.js").read_text(),
                                encoding="utf-8")
    install_modules(app, bundle, previous_path, design["extensions"])
    server.write_text(source)


BUILTIN_HASHES = {
    "home-printer": {
        "card.html": "3234268993cfd0589f3edf9a491614884a010e1d939c0dd473556fa139f63d64",
        "client.js": "fd3f3f3b562a5cad7ea694d0fbad97ffe78a8a9efc5762ff958ce20ae972337c"
    },
    "home-putty": {
        "card.html": "e771b58870a1bc1a349261b29d029259d6741a419d691a02dae902ac3bffb3a5"
    },
    "home-about": {
        "card.html": "6d2d6809dbf95b5ca308e129d979363cfa821987d2efb49ef10a8b78e30d6054"
    },
    "home-system": {
        "card.html": "c041696df178fe01c1ff1e42be04f03c5ebfe30bbf71458ed521d169a3bd35f0"
    },
    "system-linux": {
        "card.html": "f34051667fa12385abe1ef1967f7ee9ec89b5cebf76d0eeda8ef2d4c250cbaa0",
        "client.js": "e12969b9e5dd4453365f2706282e8c8d09146a42b9ad02daca2e85e25d6d4ab4"
    },
    "system-python": {
        "card.html": "e1ddb96bd9ddba43f5f5b6dc6cb668bf7d723e441e9e74bbd163c9c5b405e541",
        "client.js": "f7bf1bb61826c40685803d621a33b4ed5cc628527c56106c3e9d0708ee084726"
    },
    "system-klipper": {
        "card.html": "19ffe68601736d370459df85d62dd63a24be176ce364398f21e693734151ae85"
    },
    "system-fluidd": {
        "card.html": "d088f1802b74be373a6d8699b2b3b4912afc22004b4015b5a60b6024b5f56436"
    },
    "system-firmware": {
        "card.html": "d73f60c6dd6125259367e6dfa9a43839edcdc0465d4400639581909cf78f6043"
    },
    "system-diagnostics": {
        "card.html": "1542b43c9cd3c9b06139b3a8a171c6112f166a73f163596b461076b6df0167f1",
        "client.js": "6ba99d91205441d47e9bfedb285859e8b52f21baaa21963ea2f03cff3ee717a3"
    },
    "equipment-emmc": {
        "card.html": "b133fb7bd9627338156d1773d94a537db8d326bc196b0166a260e2b455c85143",
        "client.js": "fa9cbcc34e53630c63ee307e40f6da3b3dc21549011db57acee7a5070cae1004"
    },
    "equipment-screen": {
        "card.html": "144d10e4a4b0982006649b6d8d8fe64442691524b804a0a6017524f8af696b84"
    },
    "equipment-sensors": {
        "card.html": "561f3bd3fb6981c7f3b443a3bc9a496780f5919848f48ca98d38c586654427bc"
    },
    "development-diagnostic-export": {
        "card.html": "055472e085808e4272860f30758147fb4a2401418296dc064f7922b7a9634e4d",
        "client.js": "62a5bb49fb7948511068b471f35b22345e30a127ea75658a39bbe4dedd5e7995"
    },
    "system-rdp": {
        "client.js": "45adc236cd6508042f3720cf3d062e9635fd4b0bfa0ccc981803d5d93fe0cbe3"
    }
}

RELEASE_DESIGN = (
    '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'
    '04BRnFphk8+O//AZgtymNUUgIA'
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
