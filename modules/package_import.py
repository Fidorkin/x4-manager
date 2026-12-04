"""Inspect verified CFG packages in memory, then import one file as a draft.

No extraction to filesystem, no changes to Klipper, no execution.
"""
import hashlib
import io
import json
import os
import stat
import zipfile
import zlib

from modules import config_editor as ed, network_settings, package_store as store, config_bundle, package_status

MAX_MEMBERS = 80
MAX_EXPANDED = 2 * 1024**2
CATEGORIES = {"configs", "macros"}


def fail(code, status=400):
    raise store.StoreError(code, status)


def decode_cfg(raw):
    if len(raw) > ed.MAX_BYTES:
        fail("config_too_large", 413)
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        fail("config_not_utf8", 422)
    if "\x00" in text:
        fail("config_not_utf8", 422)
    return text


def validate_member(name, directory=False):
    if not isinstance(name, str) or "\\" in name or ":" in name:
        fail("archive_invalid")
    if directory:
        name = name.rstrip("/") + "/placeholder.cfg"
    try:
        ed.parts_for(name)
    except ed.EditorError:
        fail("archive_invalid")


def parse_legacy(pkg, raw):
    name = pkg["name"]
    if name.lower().endswith(".cfg"):
        validate_member(name)
        return {name: decode_cfg(raw)}
    if not name.lower().endswith(".zip"):
        fail("archive_format")
    result, seen, size = {}, set(), 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_MEMBERS:
                fail("archive_limit", 413)
            for info in entries:
                member = info.filename
                directory = info.is_dir()
                if info.orig_filename != member:
                    fail("archive_invalid")
                validate_member(member, directory)
                mode = (info.external_attr >> 16) & 0xFFFF
                kind = stat.S_IFMT(mode)
                if (kind not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
                        or info.flag_bits & 1
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    fail("archive_invalid")
                canonical = member.rstrip("/").casefold()
                if canonical in seen:
                    fail("archive_invalid")
                seen.add(canonical)
                if directory:
                    if info.file_size:
                        fail("archive_invalid")
                    continue
                size += info.file_size
                if size > MAX_EXPANDED or info.file_size > ed.MAX_BYTES:
                    fail("archive_limit", 413)
                with archive.open(info) as file:
                    data = file.read(ed.MAX_BYTES + 1)
                if len(data) != info.file_size:
                    fail("archive_invalid")
                result[member] = decode_cfg(data)
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, ValueError):
        fail("archive_invalid")
    if not result:
        fail("archive_invalid")
    return result


def parse_with_info(pkg, raw):
    if pkg["name"].lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                has_manifest = any(i.filename.casefold() == "manifest.json" for i in archive.infolist())
        except (OSError, zipfile.BadZipFile, ValueError):
            fail("archive_invalid")
        if has_manifest:
            manifest, entries = config_bundle.parse(raw, pkg)
            return entries, config_bundle.summary(manifest)
    return parse_legacy(pkg, raw), config_bundle.summary()


def parse_payload(pkg, raw):
    return parse_with_info(pkg, raw)[0]


def read_package(key):
    record = store.record(key)
    pkg = record["package"]
    if pkg["category"] not in CATEGORIES:
        fail("archive_format")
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
    entries, bundle = parse_with_info({**pkg, "model": record["model"]}, raw)
    return {**record, "bundle": bundle}, entries


def inventory(key):
    with store.locked():
        record, entries = read_package(key)
        listing = ed.list_configs()
        targets = {x["path"] for x in listing["items"] if x["editable"]}
        return {"key": key, "model": record["model"], "name": record["package"]["name"],
                "members": [{"path": p, "size": len(s.encode("utf-8")), "matching": p in targets}
                            for p, s in sorted(entries.items())],
                "targets": sorted(targets), "bundle": record["bundle"], "can_apply": False}


def preview_locked(key, member, target):
    ed.parts_for(target)
    record, entries = read_package(key)
    if not isinstance(member, str) or member not in entries:
        fail("archive_invalid")
    current = ed.get_document(target)
    text = entries[member]
    base = {"key": key, "model": record["model"], "member": member, "target": target,
            "root": current["root"], "base_sha": current["base_sha"],
            "revision": current["revision"], "content_sha": ed.digest(text.encode("utf-8"))}
    token = ed.digest(json.dumps(base, sort_keys=True).encode("utf-8"))
    blocker = package_status.import_blocker(key, record)
    return {**base, "token": token, "text": text, "import_blocker": blocker,
            "diff": ed.make_diff(current["current"], text),
            "can_import": not blocker and not current["has_draft"] and text != current["current"],
            "has_draft": current["has_draft"], "can_apply": False}


def change(data):
    if not isinstance(data, dict):
        fail("invalid_settings")
    action, key = data.get("action"), data.get("key")
    if action not in ("inspect", "preview", "import"):
        fail("invalid_settings")
    if action == "inspect":
        return inventory(key)
    with store.locked():
        p = preview_locked(key, data.get("member"), data.get("target"))
        if action == "preview":
            return p
        if p["import_blocker"]:
            fail(p["import_blocker"], 409)
        if data.get("confirm") is not True or data.get("token") != p["token"] or not p["can_import"]:
            fail("import_conflict", 409)
        # Recheck the local model and let change_draft recheck the active
        # file hash and empty draft revision under its own lock.
        if network_settings.load_settings()["model"] != p["model"]:
            fail("package_changed", 409)
        document = ed.change_draft({"action": "save", "path": p["target"], "root": p["root"],
                                    "base_sha": p["base_sha"], "revision": None, "text": p["text"]})
        return {"imported": True, "path": document["path"], "can_apply": False}
