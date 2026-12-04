"""Versioned configuration bundles; validate contents without extraction or execution."""
import hashlib
import io
import json
import re
import stat
import zipfile
import zlib

from modules import config_editor as ed, package_store as store, public_api

MAX_FILES = 80
MAX_EXPANDED = 2 * 1024**2
MAX_MANIFEST = 64 * 1024
PATH = re.compile(r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.[cC][fF][gG]")
MODELS = ("x4-pro", "x4-plus")
EDITIONS = ("stock", "mod", "unclassified")
CATEGORIES = ("configs", "macros")


def fail(code="config_bundle_invalid", status=400):
    raise store.StoreError(code, status)


def valid_path(path):
    if not isinstance(path, str) or not PATH.fullmatch(path):
        return False
    try:
        ed.parts_for(path)
    except ed.EditorError:
        return False
    return True


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail()
        result[key] = value
    return result


def metadata(model, edition, category, version, files):
    if (model not in MODELS or edition not in EDITIONS or category not in CATEGORIES
            or not isinstance(version, str) or not public_api.VERSION.fullmatch(version)
            or not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES):
        fail()
    seen = set()
    for path, data in files.items():
        if not valid_path(path) or path.casefold() in seen:
            fail()
        seen.add(path.casefold())
        if not isinstance(data, bytes) or len(data) > ed.MAX_BYTES:
            fail("archive_limit", 413)
        try:
            if b"\x00" in data:
                raise UnicodeError()
            data.decode("utf-8")
        except UnicodeError:
            fail("config_not_utf8", 422)
    # Reject a path that would simultaneously be a directory and file.
    for path in seen:
        if any("/".join(path.split("/")[:n]) in seen for n in range(1, len(path.split("/")))):
            fail()
    if sum(map(len, files.values())) > MAX_EXPANDED:
        fail("archive_limit", 413)
    return {"schema": 1, "kind": "x4-config-bundle", "model": model,
            "edition": edition, "category": category, "version": version,
            "files": {p: {"size": len(d), "sha256": hashlib.sha256(d).hexdigest()}
                      for p, d in sorted(files.items())}}


def encode(model, edition, category, version, files):
    manifest = metadata(model, edition, category, version, files)
    data = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    if len(data) > MAX_MANIFEST:
        fail("archive_limit", 413)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path, raw in sorted({**files, "manifest.json": data}.items()):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def parse(raw, pkg):
    files, seen, size = {}, set(), 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if not 2 <= len(infos) <= MAX_FILES + 1:
                fail("archive_limit", 413)
            for info in infos:
                name = info.filename
                if (name != info.orig_filename or info.is_dir()
                        or (name != "manifest.json" and not valid_path(name))
                        or name.casefold() in seen or info.flag_bits & 1
                        or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    fail()
                seen.add(name.casefold())
                limit = MAX_MANIFEST if name == "manifest.json" else ed.MAX_BYTES
                if info.file_size > limit:
                    fail("archive_limit", 413)
                size += info.file_size if name != "manifest.json" else 0
                if size > MAX_EXPANDED:
                    fail("archive_limit", 413)
                with archive.open(info) as file:
                    data = file.read(limit + 1)
                if len(data) != info.file_size:
                    fail()
                files[name] = data
        manifest = json.loads(files.pop("manifest.json").decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(manifest, dict):
            fail()
        expected = metadata(manifest.get("model"), manifest.get("edition"),
                            manifest.get("category"), manifest.get("version"), files)
        # Exact types matter (True == 1 in Python).
        if (type(manifest.get("schema")) is not int or manifest != expected
                or any(type(v.get("size")) is not int for v in manifest["files"].values())):
            fail()
        if (manifest["model"] != pkg.get("model") or manifest["category"] != pkg.get("category")
                or manifest["version"] != pkg.get("version")
                or (pkg.get("edition") is not None and manifest["edition"] != pkg["edition"])):
            fail("config_bundle_mismatch", 409)
        return manifest, {p: d.decode("utf-8") for p, d in files.items()}
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError,
            ValueError, UnicodeError, KeyError, TypeError, RecursionError):
        fail()


def summary(manifest=None):
    if manifest is None:
        return {"format": "legacy", "manifest_verified": False, "factory_origin_verified": False,
                "klipper_validated": False, "can_install": False}
    return {"format": "manifest", "manifest_verified": True,
            "model": manifest["model"], "edition": manifest["edition"],
            "category": manifest["category"], "version": manifest["version"],
            "file_count": len(manifest["files"]), "factory_origin_verified": False,
            "klipper_validated": False, "can_install": False}
