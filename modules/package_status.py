"""Local history of explicit public package status observations.

No background requests, telemetry, deletion, installation or retroactive
changes to drafts. A recorded revocation remains sticky until package deletion.
"""
import json
import os
import stat
import tempfile
from datetime import datetime, timezone

from modules import network_settings, package_store as store, public_api

STATES = ("listed", "revoked", "disabled", "unavailable", "error", "mismatch")
MAX_HISTORY = 12
MAX_BYTES = 16384
FIELDS = ("id", "name", "model", "category", "version", "url", "sha256", "size_bytes", "description", "edition")


def identity(record):
    p = record["package"]
    return {"model": record["model"], "release": record["release"],
            "package_id": p["id"], "sha256": p["sha256"]}


def load(key, record):
    if not isinstance(key, str) or not store.KEY.fullmatch(key):
        raise store.StoreError("invalid_settings")
    path = store.ROOT / key / "status.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {"history": [], "revoked": False}
    except OSError:
        raise store.StoreError("package_status_invalid", 409)
    try:
        with os.fdopen(fd, "rb") as file:
            st = os.fstat(file.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
                raise ValueError()
            raw = file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError()
        data = json.loads(raw)
        if (not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1
                or data.get("identity") != identity(record) or type(data.get("revoked")) is not bool
                or not isinstance(data.get("history"), list) or not 1 <= len(data["history"]) <= MAX_HISTORY):
            raise ValueError()
        for row in data["history"]:
            if (not isinstance(row, dict) or set(row) != {"status", "checked_at"}
                    or row["status"] not in STATES or not isinstance(row["checked_at"], str)
                    or len(row["checked_at"]) > 64):
                raise ValueError()
            datetime.fromisoformat(row["checked_at"])
        if any(row["status"] == "revoked" for row in data["history"]) and not data["revoked"]:
            raise ValueError()
        return data
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise store.StoreError("package_status_invalid", 409)


def public(data):
    history = data["history"]
    return {"history": history, "revoked": data["revoked"],
            "last": history[0] if history else None,
            "can_install": False, "live_status": False}


def save(key, record, status):
    if status not in STATES:
        raise store.StoreError("package_status_invalid", 409)
    previous = load(key, record)
    history = [{"status": status, "checked_at": datetime.now(timezone.utc).isoformat()}] + previous["history"]
    data = {"schema": 1, "identity": identity(record),
            "revoked": previous["revoked"] or status == "revoked",
            "history": history[:MAX_HISTORY]}
    directory = store.ROOT / key
    fd, name = tempfile.mkstemp(prefix=".status-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, directory / "status.json")
        dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return public(data)


def report(key):
    record = store.record(key)
    return public(load(key, record))


def inventory():
    data = store.inventory()
    for item in data["items"]:
        if item.get("damaged"):
            continue
        try:
            item["distribution"] = public(load(item["key"], item))
        except store.StoreError:
            item["distribution"] = {"invalid": True, "can_install": False}
    return data


def check(key):
    record = store.record(key)
    settings = network_settings.load_settings()
    if not settings["online"]:
        raise store.StoreError("offline", 403)
    if settings["model"] != record["model"]:
        raise store.StoreError("package_changed", 409)
    # Keep network operations outside the store lock. Recheck exact metadata
    # and model under lock before recording any observation.
    try:
        response = public_api.get_package_status(**identity(record))
        status = response["status"]
        if status == "listed":
            remote, local = response["package"], record["package"]
            if (response["release_version"] != record["release_version"]
                    or any(remote.get(k) != local.get(k) for k in FIELDS)):
                status = "mismatch"
    except public_api.APIError:
        status = "error"
    with store.locked():
        store.still_online(record["model"])
        current = store.record(key)
        if (identity(current) != identity(record) or current["package"] != record["package"]
                or current["release_version"] != record["release_version"]):
            raise store.StoreError("package_changed", 409)
        return save(key, current, status)


def import_blocker(key, record):
    # A missing check does not change legacy offline draft functionality.
    # Known revocation (including later network failure) blocks new imports.
    return "package_revoked" if load(key, record)["revoked"] else None
