"""Inspect a Manager source release without extracting or running its code."""
import ast
import hashlib
import io
import json
import os
import re
import stat
import zipfile
import zlib

from modules import network_settings, package_store as store

MAX_EXPANDED = 4 * 1024**2
MAX_MEMBER = 512 * 1024
MAX_MEMBERS = 160
NAME = re.compile(r"x4-manager-([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})\.zip")
PATH = re.compile(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+")
SHA = re.compile(r"[a-f0-9]{64}")
COMMIT = re.compile(r"[a-f0-9]{40}")
REQUIRED = {"app.py", "modules/__init__.py", "templates/index.html",
            "templates/sidebar.html", "static/style.css", "static/i18n.js",
            "static/locales/ru.json", "static/locales/en.json"}


def fail(code="manager_bundle_invalid", status=400):
    raise store.StoreError(code, status)


def allowed(path):
    if not isinstance(path, str) or len(path) > 240 or not PATH.fullmatch(path):
        return False
    if path == "app.py":
        return True
    folder, _, name = path.partition("/")
    suffix = name.rsplit(".", 1)[-1]
    return suffix in {"modules": {"py"}, "scripts": {"py"}, "tests": {"py"},
                      "templates": {"html"}, "static": {"js", "css", "json"}}.get(folder, set())


def version_tuple(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version):
        fail()
    return tuple(map(int, version.split(".")))


def parse(raw, current_version, expected_version, *, return_files=False):
    files, seen, size = {}, set(), 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos = z.infolist()
            if len(infos) > MAX_MEMBERS:
                fail("archive_limit", 413)
            for info in infos:
                name = info.filename
                mode = (info.external_attr >> 16) & 0xFFFF
                if (name != info.orig_filename or info.is_dir()
                        or (name != "manifest.json" and not allowed(name))
                        or name.casefold() in seen or info.flag_bits & 1
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    fail()
                seen.add(name.casefold())
                size += info.file_size
                if size > MAX_EXPANDED or info.file_size > MAX_MEMBER:
                    fail("archive_limit", 413)
                with z.open(info) as member:
                    data = member.read(MAX_MEMBER + 1)
                if len(data) != info.file_size:
                    fail()
                files[name] = data
        manifest = json.loads(files.pop("manifest.json").decode("utf-8"))
        if (not isinstance(manifest, dict) or type(manifest.get("schema")) is not int
                or manifest["schema"] != 1 or manifest.get("kind") != "x4-manager"
                or manifest.get("version") != expected_version
                or not isinstance(manifest.get("commit"), str) or not COMMIT.fullmatch(manifest["commit"])
                or not isinstance(manifest.get("files"), dict)
                or set(manifest["files"]) != set(files)
                or not REQUIRED.issubset(files)
                or not any(p.startswith("tests/test_") for p in files)):
            fail()
        if version_tuple(expected_version) <= version_tuple(current_version):
            fail("manager_not_newer", 409)
        for name, data in files.items():
            entry = manifest["files"][name]
            if (not isinstance(entry, dict) or type(entry.get("size")) is not int
                    or entry["size"] != len(data)
                    or entry.get("sha256") != hashlib.sha256(data).hexdigest()):
                fail("package_integrity", 409)
            source = data.decode("utf-8")
            if "\x00" in source:
                fail()
            if name.endswith(".py"):
                # Parse only; never import, execute or test untrusted source.
                ast.parse(source, filename=name)
            elif name.endswith(".json"):
                json.loads(source)
        app = ast.parse(files["app.py"].decode("utf-8"))
        versions = [n.value.value for n in app.body
                    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                    and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets)]
        if versions != [expected_version]:
            fail()
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError,
            ValueError, UnicodeError, KeyError, TypeError, SyntaxError, RecursionError):
        fail()
    result = {"version": expected_version, "current_version": current_version,
            "commit": manifest["commit"], "files": sorted(files), "expanded_size": size,
            "syntax_checked": True, "tests_executed": False, "signature_verified": False,
            "can_install": False}
    return (result, files) if return_files else result


def inspect(key, current_version):
    with store.locked():
        record = store.record(key)
        pkg = record["package"]
        match = NAME.fullmatch(pkg["name"])
        if pkg["category"] != "other" or not match or match[1] != pkg["version"]:
            fail()
        if network_settings.load_settings()["model"] != record["model"]:
            fail("package_changed", 409)
        path = store.ROOT / key / "payload.pkg"
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as file:
                st = os.fstat(file.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_size != pkg["size_bytes"]:
                    fail("package_integrity", 409)
                raw = file.read(store.MAX_FILE + 1)
        except OSError:
            fail("package_integrity", 409)
        if len(raw) != pkg["size_bytes"] or hashlib.sha256(raw).hexdigest() != pkg["sha256"]:
            fail("package_integrity", 409)
        return parse(raw, current_version, pkg["version"])
