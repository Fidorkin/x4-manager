"""Bounded local staging of explicitly selected public packages. Never install."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request, HTTPRedirectHandler

from modules import network_settings, public_api, feedback

ROOT = Path(__file__).resolve().parent.parent / "config" / "packages"
MAX_FILE = 8 * 1024**2
MAX_TOTAL = 128 * 1024**2
RESERVE = 512 * 1024**2
MAX_ITEMS = 100
KEY = re.compile(r"[a-f0-9]{64}")
CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class StoreError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def key_for(model, release, package):
    return hashlib.sha256(json.dumps([model, release, package["id"], package["sha256"]],
                                     separators=(",", ":")).encode()).hexdigest()


def valid_id(value):
    return type(value) is int and 0 < value < 2**53-1


def resolve_package(data):
    if (not isinstance(data, dict) or not valid_id(data.get("release"))
            or not valid_id(data.get("package_id"))):
        raise StoreError("invalid_settings")
    settings = network_settings.load_settings()
    if not settings["online"]:
        raise StoreError("offline", 403)
    model = settings["model"]
    if not model:
        raise StoreError("select_model", 409)
    # Re-fetch the current release from the public API, not a browser-supplied URL.
    try:
        page = public_api.get_updates(model, before=data["release"] + 1)
    except public_api.APIError:
        raise StoreError("server_unavailable", 502)
    if page["enabled"]:
        for release in page["items"]:
            if release["id"] == data["release"]:
                for package in release["packages"]:
                    if package["id"] == data["package_id"]:
                        public_api._validate_package(package, model)
                        if package["category"] == "emmc" or package["size_bytes"] > MAX_FILE:
                            raise StoreError("package_too_large", 413)
                        if package["sha256"] != data.get("sha256") or data.get("model") != model:
                            raise StoreError("package_changed", 409)
                        return model, release, package
    raise StoreError("package_unavailable", 409)


def still_online(model):
    settings = network_settings.load_settings()
    if not settings["online"] or settings["model"] != model:
        raise StoreError("package_changed", 409)


def open_download(package):
    url = package["url"]
    if not public_api._package_url(url, package["category"]) or package["category"] == "emmc":
        raise StoreError("package_unavailable")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    initial = urlsplit(url).hostname
    for _ in range(3):
        try:
            return opener.open(Request(url, headers={"Accept-Encoding": "identity",
                                                      "User-Agent": "X4-Manager"}), timeout=4)
        except HTTPError as exc:
            with exc:
                if exc.code not in (301, 302, 303, 307, 308) or initial != "github.com":
                    raise StoreError("download_failed", 502)
                target = exc.headers.get("Location", "")
            try:
                u = urlsplit(target)
                if (u.scheme != "https" or u.hostname not in CDN or u.username or u.password
                        or u.port or u.fragment or len(target) > 8192):
                    raise StoreError("download_redirect", 502)
            except ValueError:
                raise StoreError("download_redirect", 502)
            url = target
        except (URLError, OSError, ValueError):
            raise StoreError("download_failed", 502)
    raise StoreError("download_redirect", 502)


def hash_file(path, expected_size):
    sha, count = hashlib.sha256(), 0
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as file:
            st = os.fstat(file.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size != expected_size:
                raise StoreError("package_integrity", 409)
            while True:
                chunk = file.read(65536)
                if not chunk:
                    break
                count += len(chunk)
                if count > expected_size:
                    raise StoreError("package_integrity", 409)
                sha.update(chunk)
    except OSError:
        raise StoreError("package_integrity", 409)
    if count != expected_size:
        raise StoreError("package_integrity", 409)
    return sha.hexdigest()


def stream_to(package, path, model):
    expected = package["size_bytes"]
    sha, count = hashlib.sha256(), 0
    deadline = time.monotonic() + 12
    try:
        with open_download(package) as response, path.open("xb") as file:
            if response.status != 200 or response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise StoreError("download_failed", 502)
            length = response.headers.get("Content-Length")
            if length is not None and length != str(expected):
                raise StoreError("package_integrity", 409)
            while True:
                still_online(model)
                if time.monotonic() > deadline:
                    raise StoreError("download_timeout", 504)
                # read1 bounds waiting for a full buffer on a slow connection.
                chunk = response.read1(min(65536, expected - count + 1))
                if not chunk:
                    break
                count += len(chunk)
                if count > expected:
                    raise StoreError("package_integrity", 409)
                if shutil.disk_usage(ROOT).free < RESERVE + len(chunk):
                    raise StoreError("package_space", 507)
                sha.update(chunk)
                file.write(chunk)
            file.flush()
            os.fsync(file.fileno())
    except (OSError, URLError, ValueError):
        raise StoreError("download_failed", 502)
    if count != expected or sha.hexdigest() != package["sha256"]:
        raise StoreError("package_integrity", 409)
    still_online(model)


@contextmanager
def locked():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StoreError("package_busy", 409)
        # Clear interrupted staging attempts only while holding the lock.
        for temp in ROOT.glob(".incoming-*"):
            if temp.is_dir() and not temp.is_symlink():
                shutil.rmtree(temp)
        yield


def record(key):
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise StoreError("invalid_settings")
    path = ROOT / key
    try:
        if path.is_symlink() or not path.is_dir():
            raise OSError()
        meta = path / "metadata.json"
        if meta.is_symlink() or meta.stat().st_size > 32768:
            raise OSError()
        data = json.loads(meta.read_text(encoding="utf-8"))
        package = data["package"]
        public_api._validate_package(package, data["model"])
        if (key_for(data["model"], data["release"], package) != key
                or data["key"] != key or not valid_id(data["release"])
                or not isinstance(data.get("release_version"), str)
                or not public_api.VERSION.fullmatch(data["release_version"])
                or package["size_bytes"] > MAX_FILE or package["category"] == "emmc"):
            raise ValueError()
        payload = path / "payload.pkg"
        st = payload.lstat()
        data["size_ok"] = stat.S_ISREG(st.st_mode) and st.st_size == package["size_bytes"]
        return data
    except (OSError, ValueError, KeyError, TypeError, public_api.APIError):
        raise StoreError("package_integrity", 409)


def inventory():
    items = []
    for path in sorted(ROOT.glob("*")):
        if KEY.fullmatch(path.name):
            try:
                items.append(record(path.name))
            except StoreError:
                items.append({"key": path.name, "size_ok": False, "damaged": True})
    return {"items": items, "max_file": MAX_FILE, "max_total": MAX_TOTAL}


def stage(data):
    model, release, package = resolve_package(data)
    key = key_for(model, release["id"], package)
    with locked():
        still_online(model)
        final = ROOT / key
        if final.exists():
            return verify_locked(key)
        paths = [p for p in ROOT.iterdir() if KEY.fullmatch(p.name)]
        # Account for actual on-disk files, including damaged entries.
        total = 0
        for path in paths:
            if path.is_dir() and not path.is_symlink():
                for child in path.iterdir():
                    st = child.lstat()
                    if stat.S_ISREG(st.st_mode):
                        total += st.st_size
        if (len(paths) >= MAX_ITEMS or total + package["size_bytes"] + 32768 > MAX_TOTAL
                or shutil.disk_usage(ROOT).free < RESERVE + package["size_bytes"] + 32768):
            raise StoreError("package_space", 507)
        temp = Path(tempfile.mkdtemp(prefix=".incoming-", dir=ROOT))
        try:
            stream_to(package, temp / "payload.pkg", model)
            metadata = {"key": key, "model": model, "release": release["id"],
                        "release_version": release["version"], "package": package}
            with (temp / "metadata.json").open("x", encoding="utf-8") as file:
                json.dump(metadata, file, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())
            os.rename(temp, final)
            result = {**metadata, "size_ok": True, "verified": True}
            if data.get("download_consent") is True:
                result["download_reported"] = feedback.report_download(metadata)
            return result
        finally:
            if temp.exists():
                shutil.rmtree(temp)


def verify_locked(key):
    data = record(key)
    pkg = data["package"]
    if not data["size_ok"] or hash_file(ROOT / key / "payload.pkg", pkg["size_bytes"]) != pkg["sha256"]:
        raise StoreError("package_integrity", 409)
    return {**data, "verified": True}


def change(data):
    if not isinstance(data, dict):
        raise StoreError("invalid_settings")
    action = data.get("action")
    if action == "stage":
        return stage(data)
    key = data.get("key")
    if action not in ("verify", "delete") or not isinstance(key, str) or not KEY.fullmatch(key):
        raise StoreError("invalid_settings")
    with locked():
        if action == "verify":
            return verify_locked(key)
        path = ROOT / key
        if not path.is_dir() or path.is_symlink():
            raise StoreError("package_unavailable", 404)
        shutil.rmtree(path)
        return {"deleted": True}
