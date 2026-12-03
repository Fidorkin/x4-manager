"""Inspect a declared primary MCU firmware target; no flashing or bootloader access."""
import hashlib
import io
import json
import os
import re
import stat
import zipfile
import zlib

from modules import hardware, device_info, network_settings, package_store as store

MAX_BINARY = 2 * 1024**2
MAX_MANIFEST = 16384
SHA = re.compile(r"[a-f0-9]{64}")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}")
FIELDS = {"schema", "kind", "model", "version", "mcu_type", "board_revision",
          "bootloader", "usb_vid", "usb_pid", "klipper_version", "image_sha256", "image_size"}


def fail(code="firmware_bundle_invalid", status=400):
    raise store.StoreError(code, status)


def parse(raw, package):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) != 2 or {i.filename for i in entries} != {"manifest.json", "firmware.bin"}:
                fail()
            files = {}
            for entry in entries:
                limit = MAX_MANIFEST if entry.filename == "manifest.json" else MAX_BINARY
                mode = (entry.external_attr >> 16) & 0xFFFF
                if (entry.orig_filename != entry.filename or entry.is_dir()
                        or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                        or entry.flag_bits & 1
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or not 0 < entry.file_size <= limit):
                    fail()
                with archive.open(entry) as member:
                    data = member.read(limit + 1)
                if len(data) != entry.file_size:
                    fail()
                files[entry.filename] = data
        m = json.loads(files["manifest.json"].decode("utf-8"))
        image = files["firmware.bin"]
        if (not isinstance(m, dict) or set(m) != FIELDS
                or type(m["schema"]) is not int or m["schema"] != 1
                or m["kind"] != "x4-primary-mcu"
                or m["model"] not in hardware.MODELS or m["model"] != package["model"]
                or m["version"] != package["version"]
                or any(not isinstance(m[k], str) or not TOKEN.fullmatch(m[k])
                       for k in ("mcu_type", "board_revision", "bootloader", "klipper_version"))
                or any(not isinstance(m[k], str) or not hardware.USB_ID.fullmatch(m[k])
                       for k in ("usb_vid", "usb_pid"))
                or type(m["image_size"]) is not int or m["image_size"] != len(image)
                or not isinstance(m["image_sha256"], str) or not SHA.fullmatch(m["image_sha256"])
                or m["image_sha256"] != hashlib.sha256(image).hexdigest()):
            fail()
        return m
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile, zlib.error,
            RuntimeError, NotImplementedError, RecursionError):
        fail()


def compare(manifest, identity, live, model):
    snapshot = identity.get("snapshot", {})
    primary = snapshot.get("primary")
    controllers = [c for c in live.get("controllers", []) if c.get("name") == "mcu"]
    controller = controllers[0] if len(controllers) == 1 else {}
    checks = []

    def add(key, expected, actual):
        # None is always unknown; never infer a match from missing metadata.
        state = "fw_unknown" if actual is None or actual == "" else (
            "fw_match" if expected == actual else "fw_mismatch")
        checks.append({"key": key, "expected": expected, "actual": actual, "state": state})

    add("model", manifest["model"], model)
    add("preflight_identity", "identity_match", identity.get("status"))
    add("status", "ready", live.get("state"))
    add("controller", manifest["mcu_type"], controller.get("type"))
    add("fw_usb", manifest["usb_vid"] + ":" + manifest["usb_pid"],
        primary["vid"] + ":" + primary["pid"] if hardware.valid_identity(primary) else None)
    add("fw_host_klipper", manifest["klipper_version"], live.get("klipper_version"))
    # Neither physical PCB revision nor bootloader details can be proven by
    # a USB ID, model selection, running MCU type or a package declaration.
    add("fw_board_revision", manifest["board_revision"], None)
    add("fw_bootloader", manifest["bootloader"], None)
    return {"manifest": manifest, "checks": checks, "current_mcu_version": controller.get("version"),
            "metadata_match": all(c["state"] == "fw_match" for c in checks[:-2]),
            "hardware_compatible": False, "signature_verified": False, "can_flash": False}


def inspect(key):
    with store.locked():
        record = store.record(key)
        pkg = record["package"]
        if pkg["category"] != "firmware" or not pkg["name"].lower().endswith(".zip"):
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
    # No store lock while doing hardware observations. No operation uses
    # the result as authorization; it is a point-in-time comparison only.
    identity = hardware.report(model)
    live = device_info.firmware()
    if network_settings.load_settings()["model"] != model:
        fail("package_changed", 409)
    return compare(manifest, identity, live, model)
