"""Install the X4 card runtime alongside the validated home installer payload."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import shlex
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
REPAIR_LOCK = threading.Lock()
UNINSTALL_LOCK = threading.Lock()
last_sync = 0


def fetch(**query):
    with urlopen(API + "?" + urlencode(dict(query, format=3)), timeout=12) as response:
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


def authorize(operation):
    if os.geteuid() == 0:
        raise SystemExit("Run as the user running X4 Manager.")
    token = secrets.token_urlsafe(24)
    save(STATE.parent / ("." + operation + "-authorization"), {
        "hash": hashlib.sha256(token.encode()).hexdigest(),
        "expires": time.time() + 180,
    })
    print(token)


RDP_REPAIR = "set -eu\ngrep -Eq '^VERSION_ID=\"?10\"?$' /etc/os-release\ntest \"$(findmnt -n -o SOURCE -T /var/log)\" = /dev/zram1\ntest \"$(systemctl show -p User --value xrdp)\" = xrdp\ntest \"$(systemctl show -p Group --value xrdp)\" = xrdp\ntest ! -e /var/log/xrdp.log && test ! -L /var/log/xrdp.log || { echo 'XRDP log exists; check journalctl -u xrdp.' >&2; exit 1; }\nif systemctl is-active --quiet xrdp; then exit 1; fi\nsudo -n install -d /etc/systemd/system/xrdp.service.d\nsudo -n sh -c 'set -C; umask 022; cat > /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf' <<'X4XRDP'\n[Unit]\nAfter=armbian-zram-config.service armbian-ramlog.service\nRequiresMountsFor=/var/log\n\n[Service]\nExecStartPre=+/bin/sh -c 'echo \"f /var/log/xrdp.log 0640 xrdp xrdp - -\" | /usr/bin/systemd-tmpfiles --create -'\nX4XRDP\nrollback() {\n  sudo -n rm -f /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf\n  sudo -n systemctl daemon-reload\n}\ntrap rollback EXIT\nsudo -n systemctl daemon-reload\nsudo -n systemctl restart xrdp\nsleep 3\nsystemctl is-active xrdp\nss -H -ltn '( sport = :3389 )' | grep LISTEN\ntrap - EXIT"


def repair_rdp(token):
    with REPAIR_LOCK:
        authorization = STATE.parent / ".rdp-authorization"
        try:
            expected = json.loads(authorization.read_text())
        except FileNotFoundError:
            raise PermissionError("authorization_required")
        digest = hashlib.sha256(token.encode()).hexdigest()
        if expected["expires"] < time.time() or not secrets.compare_digest(expected["hash"], digest):
            raise PermissionError("authorization_required")
        data = sync()
        item = data["items"].get("system-rdp", {})
        if "system-rdp" not in data["catalog"] or item.get("action") != "repair-xrdp-log":
            raise ValueError("extension_disabled")
        authorization.unlink()
        result = subprocess.run(["/bin/bash", "-c", RDP_REPAIR],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=45, text=True)
        return {"ok":result.returncode == 0, "output":result.stdout[-3000:]}


UNINSTALL_SCRIPT = "set -eu\nworkspace=/home/mks/x4-manager\nunit=/etc/systemd/system/x4-manager-home.service\ntest -d \"$workspace\"\ntest \"$(realpath -- \"$workspace\")\" = \"$workspace\"\ntest -f \"$workspace/app/core/manager_cards.py\"\nif systemctl cat x4-manager-home.service >/dev/null 2>&1; then\n    systemctl disable --now x4-manager-home.service\nfi\nrm -f -- \"$unit\" /etc/systemd/system/multi-user.target.wants/x4-manager-home.service\nsystemctl daemon-reload\npkill -TERM -u mks -f '^(/usr/bin/)?python3(\\.[0-9]+)?( -B)? /home/mks/x4-manager/app/core/api_server\\.py([[:space:]]|$)' || [ \"$?\" -eq 1 ]\nrm -rf --one-file-system -- \"$workspace\"\ntest ! -e \"$workspace\"\nprintf '%s\\n' 'X4 Manager installation removed.'"


def authorize_uninstall():
    if os.geteuid() == 0:
        raise SystemExit("Run as mks without sudo. The command will request sudo itself.")
    marker_id = secrets.token_hex(16)
    marker = STATE.parent / (".uninstall-confirm-" + marker_id)
    wait_for_confirmation = """
set -eu
marker=$1
attempt=0
while [ "$attempt" -lt 180 ]; do
    if [ -f "$marker" ]; then
        rm -f -- "$marker"
        sleep 3
        exit 0
    fi
    sleep 1
    attempt=$((attempt + 1))
done
exit 3
"""
    # The privileged service receives a fixed command. The only parameter is a
    # fresh marker path generated here, independently of any HTTP input.
    script = "(/bin/sh -c " + shlex.quote(wait_for_confirmation) + ' wait "$1") || exit $?\n'
    script += UNINSTALL_SCRIPT
    subprocess.run(
        ["sudo", "/usr/bin/systemd-run", "--unit=x4-manager-uninstall",
         "--collect", "--property=RuntimeMaxSec=210",
         "/bin/sh", "-c", script, "uninstall", str(marker)],
        check=True,
    )
    token = secrets.token_urlsafe(24)
    save(STATE.parent / ".uninstall-authorization", {
        "hash": hashlib.sha256(token.encode()).hexdigest(),
        "expires": time.time() + 175,
        "marker": marker_id,
    })
    print(token)


def schedule_uninstall(token):
    with UNINSTALL_LOCK:
        workspace = Path("/home/mks/x4-manager")
        if ROOT != workspace / "app" / "core" or workspace.resolve() != workspace:
            raise ValueError("unsupported_installation")
        authorization = STATE.parent / ".uninstall-authorization"
        try:
            expected = json.loads(authorization.read_text())
        except FileNotFoundError:
            raise PermissionError("authorization_required")
        digest = hashlib.sha256(token.encode()).hexdigest()
        if expected["expires"] < time.time() or not secrets.compare_digest(expected["hash"], digest):
            raise PermissionError("authorization_required")
        if not re.fullmatch(r"[a-f0-9]{32}", expected["marker"]):
            raise PermissionError("authorization_required")
        if service("x4-manager-uninstall.service") != "active":
            return False
        marker = STATE.parent / (".uninstall-confirm-" + expected["marker"])
        authorization.unlink()
        with marker.open("x"):
            pass
        return True


def handle(handler, install=False):
    try:
        body = None
        if install:
            size = int(handler.headers.get("Content-Length", "0"))
            if (not 0 < size <= 512 or handler.headers.get("X-X4-Action") not in ("install", "repair-rdp", "uninstall")
                    or handler.headers.get("Origin") != "http://" + handler.headers.get("Host", "")):
                return handler._send_json(403, {"error":"invalid_request"})
            body = json.loads(handler.rfile.read(size))
            if not isinstance(body, dict) or not body:
                raise ValueError("missing action")
            action = handler.headers.get("X-X4-Action")
            if action in ("repair-rdp", "uninstall"):
                token = body.get("token")
                if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
                    raise PermissionError("authorization_required")
                if action == "uninstall":
                    if body.get("confirm") is not True:
                        raise PermissionError("confirmation_required")
                    if not schedule_uninstall(token):
                        return handler._send_json(503, {"error":"uninstall_not_scheduled"})
                    return handler._send_json(202, {"scheduled":True})
                return handler._send_json(200, repair_rdp(token))
        data = sync(body)
        info = os.statvfs("/")
        values = {
            "address": handler.connection.getsockname()[0],
            "os": os_release(), "architecture": os.uname().machine,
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
    html = (web / "index.html").read_text()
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
    js = web / "app.js"
    original = web / "app.base.js"
    if not original.exists():
        shutil.copyfile(str(js), str(original))
    js.write_text(original.read_text() + "\n" + (ROOT / "manager_cards.js").read_text())
    save(app / "manager-cards.json", bundle)
    server.write_text(source)


if __name__ == "__main__":
    if sys.argv[1] == "authorize-uninstall":
        authorize_uninstall()
    elif sys.argv[1] == "authorize-rdp":
        authorize("rdp")
    elif sys.argv[1] == "download":
        package = fetch(kit=1)
        check_catalog(package)
        save(ROOT / "kit.json", package)
    elif sys.argv[1] == "install":
        previous_path = Path(sys.argv[3]) if len(sys.argv) > 3 else None
        install_runtime(Path(sys.argv[2]), json.loads((ROOT / "kit.json").read_text()), previous_path)
