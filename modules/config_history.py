"""Local plan journal and read-only comparison with observed CFG files."""
import fcntl
import json
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from modules import config_editor as ed, config_plan, hardware, network_settings

ROOT = Path(__file__).resolve().parent.parent / "config" / "config-history"
MAX_RECORDS = 40
MAX_RECORD_BYTES = 512 * 1024
ID = re.compile(r"[a-f0-9]{32}")
SHA = re.compile(r"[a-f0-9]{64}")


def now():
    return datetime.now(timezone.utc).isoformat()


def fail(code, status=409):
    raise ed.EditorError(code, status)


def valid_hash(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


@contextmanager
def locked():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("history_busy")
        yield


def path_for(key):
    if not isinstance(key, str) or not ID.fullmatch(key):
        fail("invalid_settings", 400)
    return ROOT / (key + ".json")


def load(key):
    path = path_for(key)
    try:
        if path.is_symlink() or path.stat().st_size > MAX_RECORD_BYTES:
            raise ValueError()
        data = json.loads(path.read_text(encoding="utf-8"))
        m = data["manifest"]
        if (data["id"] != key or data["schema"] != 1
                or not valid_hash(data["token"])
                or not isinstance(data["created_at"], str)
                or m["schema"] != 1 or m["model"] not in hardware.MODELS
                or not isinstance(m["root"], str) or not valid_hash(m["passport_sha256"])
                or not isinstance(m["source_files"], list) or not isinstance(m["changes"], list)
                or not 1 <= len(m["source_files"]) <= ed.MAX_FILES
                or not 1 <= len(m["changes"]) <= ed.MAX_DRAFTS):
            raise ValueError()
        ed.parts_for(m["main"])
        sources = {}
        for s in m["source_files"]:
            ed.parts_for(s["path"])
            if s["path"] in sources or not valid_hash(s["sha256"]):
                raise ValueError()
            sources[s["path"]] = s["sha256"]
        if m["main"] not in sources:
            raise ValueError()
        seen = set()
        for c in m["changes"]:
            ed.parts_for(c["path"])
            if (c["path"] in seen or sources.get(c["path"]) != c["before_sha256"]
                    or not valid_hash(c["after_sha256"])
                    or c["after_sha256"] == c["before_sha256"]):
                raise ValueError()
            seen.add(c["path"])
        if ed.digest(config_plan.canonical({"manifest": m, "reasons": []})) != data["token"]:
            raise ValueError()
        return data
    except FileNotFoundError:
        fail("history_missing", 404)
    except (OSError, ValueError, TypeError, KeyError, ed.EditorError):
        fail("history_invalid")


def save(data):
    raw = config_plan.canonical(data)
    if len(raw) > MAX_RECORD_BYTES:
        fail("history_limit")
    fd, temp = tempfile.mkstemp(prefix=".record-", dir=ROOT)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path_for(data["id"]))
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def entries():
    return [p.stem for p in ROOT.glob("*.json") if ID.fullmatch(p.stem)]


def inventory():
    items = []
    for key in entries():
        try:
            d = load(key)
            last = d.get("observation")
            items.append({"id": key, "created_at": d["created_at"], "model": d["manifest"]["model"],
                          "count": len(d["manifest"]["changes"]), "token": d["token"],
                          "observation": last})
        except ed.EditorError:
            items.append({"id": key, "damaged": True})
    return {"items": sorted(items, key=lambda x: x.get("created_at", ""), reverse=True),
            "max_records": MAX_RECORDS}


def register(token):
    with locked():
        result, _ = config_plan.verify(token)
        if not result["can_export"]:
            fail("plan_blocked")
        for key in entries():
            try:
                existing = load(key)
            except ed.EditorError:
                continue
            if existing["token"] == token:
                return existing
        if len(entries()) >= MAX_RECORDS:
            fail("history_limit")
        data = {"schema": 1, "id": uuid.uuid4().hex, "token": token,
                "created_at": now(), "manifest": result["manifest"], "observation": None}
        save(data)
        return data


def compare(manifest):
    listing = ed.list_configs()
    root, main = ed.config_root()
    if listing["truncated"] or str(root) != listing["root"] or main != listing["main"]:
        fail("plan_incomplete")
    identity = hardware.load_passport()
    passport_hash = ed.digest(config_plan.canonical(identity)) if identity else None
    if (str(root) != manifest["root"] or main != manifest["main"]
            or network_settings.load_settings()["model"] != manifest["model"]
            or passport_hash != manifest["passport_sha256"]):
        fail("history_context")
    expected = {s["path"]: s["sha256"] for s in manifest["source_files"]}
    proposed = {c["path"]: c["after_sha256"] for c in manifest["changes"]}
    observed = {}
    total = 0
    for item in listing["items"]:
        if not item["editable"]:
            fail("plan_incomplete")
        text, sha = ed.read_config(root, item["path"])
        total += len(text.encode("utf-8"))
        if total > config_plan.MAX_TOTAL:
            fail("plan_incomplete")
        observed[item["path"]] = sha
    rows = []
    for name in sorted(set(expected) | set(observed)):
        actual = observed.get(name)
        if name not in observed:
            state = "history_removed"
        elif name not in expected:
            state = "history_added"
        elif name in proposed and actual == proposed[name]:
            state = "history_after"
        elif actual == expected[name]:
            state = "history_before" if name in proposed else "history_unchanged"
        else:
            state = "history_other"
        rows.append({"path": name, "state": state, "observed_sha256": actual})
    states = {row["state"] for row in rows}
    if states & {"history_removed", "history_added", "history_other"}:
        outcome = "history_mismatch"
    elif "history_after" in states and "history_before" in states:
        outcome = "history_partial"
    elif "history_after" in states:
        outcome = "history_matches"
    else:
        outcome = "history_pending"
    return {"checked_at": now(), "outcome": outcome, "files": rows,
            "klipper_state": hardware.moonraker("/printer/info").get("state", "unavailable"),
            "loaded_config_verified": False}


def observe(key):
    with locked():
        data = load(key)
        data["observation"] = compare(data["manifest"])
        save(data)
        return data


def delete(key):
    with locked():
        path = path_for(key)
        try:
            path.unlink()
        except FileNotFoundError:
            fail("history_missing", 404)
        return {"deleted": True}


def change(data):
    if not isinstance(data, dict):
        fail("invalid_settings", 400)
    action = data.get("action")
    if action == "register":
        return register(data.get("token"))
    if action == "observe":
        return observe(data.get("id"))
    if action == "delete" and data.get("confirm") is True:
        return delete(data.get("id"))
    fail("invalid_settings", 400)
