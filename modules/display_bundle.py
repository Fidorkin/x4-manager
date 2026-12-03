"""Read-only display interface package inspection. No extraction or service changes."""
import hashlib
import io
import json
import os
import platform
import re
import stat
import zipfile
import zlib

from modules import device_info, hardware, network_settings, package_store as store

MAX_EXPANDED = 4 * 1024**2
MAX_MEMBER = 2 * 1024**2
MAX_MEMBERS = 120
MAX_MANIFEST = 64 * 1024
SERVICES = {"makerbase-client", "KlipperScreen"}
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}")
PATH = re.compile(r"payload/(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*")
RESOLUTION = re.compile(r"[1-9][0-9]{0,4}x[1-9][0-9]{0,4}")
FIELDS = {"schema", "kind", "model", "version", "service", "architecture",
          "os_id", "os_version", "host_board", "screen_model", "resolution", "files"}


def fail(code="display_bundle_invalid", status=400):
    raise store.StoreError(code, status)


def allowed(name):
    return (isinstance(name, str) and len(name) <= 240
            and PATH.fullmatch(name) is not None and len(name.split("/")) <= 10)


def parse(raw, package):
    files, seen, size = {}, set(), 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if not 2 <= len(entries) <= MAX_MEMBERS:
                fail("archive_limit", 413)
            for entry in entries:
                name = entry.filename
                mode = (entry.external_attr >> 16) & 0xFFFF
                if (entry.orig_filename != name or entry.is_dir()
                        or (name != "manifest.json" and not allowed(name))
                        or name.casefold() in seen or entry.flag_bits & 1
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    fail()
                seen.add(name.casefold())
                limit = MAX_MANIFEST if name == "manifest.json" else MAX_MEMBER
                size += entry.file_size
                if entry.file_size > limit or size > MAX_EXPANDED:
                    fail("archive_limit", 413)
                with archive.open(entry) as member:
                    data = member.read(limit + 1)
                if len(data) != entry.file_size:
                    fail()
                files[name] = data
        m = json.loads(files.pop("manifest.json").decode("utf-8"))
        if (not isinstance(m, dict) or set(m) != FIELDS
                or type(m["schema"]) is not int or m["schema"] != 1
                or m["kind"] != "x4-display-interface"
                or m["model"] not in hardware.MODELS or m["model"] != package["model"]
                or m["version"] != package["version"]
                or m["service"] not in SERVICES
                or any(not isinstance(m[k], str) or not TOKEN.fullmatch(m[k])
                       for k in ("architecture", "os_id", "os_version", "screen_model"))
                or not isinstance(m["host_board"], str) or not 1 <= len(m["host_board"]) <= 256
                or not isinstance(m["resolution"], str) or not RESOLUTION.fullmatch(m["resolution"])
                or not isinstance(m["files"], dict) or set(m["files"]) != set(files)):
            fail()
        # Prevent file/directory collisions in the eventual staging layout.
        folded = {p.casefold() for p in files}
        for name, data in files.items():
            chunks = name.casefold().split("/")
            if any("/".join(chunks[:i]) in folded for i in range(1, len(chunks))):
                fail()
            entry = m["files"][name]
            if (not isinstance(entry, dict) or set(entry) != {"size", "sha256"}
                    or type(entry["size"]) is not int or entry["size"] != len(data)
                    or entry["sha256"] != hashlib.sha256(data).hexdigest()):
                fail("package_integrity", 409)
        return m
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile, zlib.error,
            RuntimeError, NotImplementedError, RecursionError):
        fail()


def host():
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    return {"architecture": platform.machine(), "os_id": release.get("ID"),
            "os_version": release.get("VERSION_ID"),
            "host_board": hardware.read_text(hardware.DT / "model")}


def compare(manifest, model, identity, system, display):
    checks = []

    def add(key, expected, actual):
        state = "fw_unknown" if actual is None or actual == "" else (
            "fw_match" if expected == actual else "fw_mismatch")
        checks.append({"key": key, "expected": expected, "actual": actual, "state": state})

    add("model", manifest["model"], model)
    add("preflight_identity", "identity_match", identity.get("status"))
    add("architecture", manifest["architecture"], system.get("architecture"))
    add("display_os_id", manifest["os_id"], system.get("os_id"))
    add("display_os_version", manifest["os_version"], system.get("os_version"))
    add("board", manifest["host_board"], system.get("host_board"))
    matches = [s for s in display.get("services", []) if s.get("name") == manifest["service"]]
    service = matches[0] if len(matches) == 1 else {}
    add("display_target_service", "loaded", service.get("LoadState"))
    # Virtual framebuffer dimensions and DRM mode listings are not proof
    # of physical panel resolution, touch calibration or hardware model.
    add("display_screen_model", manifest["screen_model"], None)
    add("display_resolution", manifest["resolution"], None)
    return {"manifest": manifest, "checks": checks,
            "service_state": service.get("ActiveState"),
            "metadata_match": all(c["state"] == "fw_match" for c in checks[:-2]),
            "hardware_compatible": False, "signature_verified": False, "can_install": False}


def inspect(key):
    with store.locked():
        record = store.record(key)
        pkg = record["package"]
        if pkg["category"] != "interfaces" or not pkg["name"].lower().endswith(".zip"):
            fail()
        model = network_settings.load_settings()["model"]
        if not model or model != record["model"]:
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
        manifest = parse(raw, pkg)
    identity = hardware.report(model)
    live = device_info.display()
    system = host()
    if network_settings.load_settings()["model"] != model:
        fail("package_changed", 409)
    return compare(manifest, model, identity, system, live)
