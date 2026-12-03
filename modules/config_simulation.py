"""Rehearse a verified CFG plan using private temporary copies only.

No live configuration write, Klipper command, service restart or physical
compatibility authorization. This is not a crash-safe production installer.
"""
import os
import tempfile
from pathlib import Path

from modules import config_editor as ed, config_plan, config_transaction


class InjectedFailure(Exception):
    pass


def fail():
    raise ed.EditorError("simulation_failed", 409)


def snapshot(result, payloads):
    manifest = result["manifest"]
    root = Path(manifest["root"])
    original, proposed = {}, {}
    total = 0
    for row in manifest["source_files"]:
        name = row["path"]
        ed.parts_for(name)
        if name in original:
            fail()
        text, sha = ed.read_config(root, name)
        raw = text.encode("utf-8")
        total += len(raw)
        if sha != row["sha256"] or ed.digest(raw) != sha:
            raise ed.EditorError("plan_changed", 409)
        if total > config_plan.MAX_TOTAL:
            fail()
        original[name] = raw
    for change in manifest["changes"]:
        name = change["path"]
        if name not in original or name in proposed or name not in payloads:
            fail()
        data = payloads[name]
        if (ed.digest(original[name]) != change["before_sha256"]
                or not isinstance(data, bytes)
                or len(data) != change["size_bytes"]
                or ed.digest(data) != change["after_sha256"]
                or len(data) > ed.MAX_BYTES):
            fail()
        proposed[name] = data
    if not proposed or set(proposed) != set(payloads):
        fail()
    if sum(map(len, proposed.values())) > config_plan.MAX_BUNDLE:
        fail()
    return original, proposed


def _write(root, name, data):
    # root is exclusively a fresh directory made by TemporaryDirectory below.
    path = root.joinpath(*ed.parts_for(name))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".change-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _matches(root, expected):
    actual = {p.relative_to(root).as_posix()
              for p in root.rglob("*") if p.is_file()}
    return actual == set(expected) and all(
        ed.read_config(root, name)[1] == ed.digest(data)
        for name, data in expected.items())


def _scenario(original, proposed, inject_failure):
    # No caller-supplied path. Always start with private disposable copies.
    with tempfile.TemporaryDirectory(prefix="x4-cfg-rehearsal-") as directory:
        root = Path(directory)
        for name, data in original.items():
            _write(root, name, data)
        if not _matches(root, original):
            fail()
        attempted = []
        try:
            for name, data in sorted(proposed.items()):
                if ed.read_config(root, name)[1] != ed.digest(original[name]):
                    fail()
                # Track before replacement so even a post-rename I/O failure
                # is included in the restoration attempt.
                attempted.append(name)
                _write(root, name, data)
                if inject_failure:
                    raise InjectedFailure()
            if not _matches(root, {**original, **proposed}):
                fail()
        except BaseException as exc:
            for name in reversed(attempted):
                _write(root, name, original[name])
            if not _matches(root, original):
                fail()
            if isinstance(exc, InjectedFailure):
                return {"scenario": "rollback", "passed": True, "replaced": len(attempted)}
            raise
        if inject_failure:
            fail()
        return {"scenario": "apply", "passed": True, "replaced": len(attempted)}


def run(token):
    result, payloads = config_plan.verify(token)
    if not result["can_export"]:
        raise ed.EditorError("plan_blocked", 409)
    original, proposed = snapshot(result, payloads)
    try:
        scenarios = [_scenario(original, proposed, False),
                     _scenario(original, proposed, True),
                     config_transaction.rehearse(original, proposed)]
    except (OSError, config_transaction.TransactionError) as exc:
        raise ed.EditorError("simulation_failed", 409) from exc
    # Compare against a fresh plan again after rehearsal. No live lock against
    # external writers and no claim that the result remains current afterward.
    latest, _ = config_plan.verify(token)
    if not latest["can_export"]:
        raise ed.EditorError("plan_blocked", 409)
    return {"token": result["token"], "files": len(original), "changes": len(proposed),
            "scenarios": scenarios, "passed": True, "live_files_written": False,
            "klipper_validated": False, "can_apply": False}
