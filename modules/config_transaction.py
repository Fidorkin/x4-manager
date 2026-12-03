"""Experimental persistent CFG transaction on private lab copies only.

No printer paths, service control, network calls or live-apply entry point.
The caller creates a private TemporaryDirectory; the workspace is a new
child named lab. A journal persists across process death within that lab.
"""
import json
import os
import stat
import tempfile
from pathlib import Path

from modules import config_editor as ed, config_plan

MAX_JOURNAL = 512 * 1024


class TransactionError(Exception):
    pass


def require(condition):
    if not condition:
        raise TransactionError("Invalid or conflicting laboratory transaction")


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(root, path, data):
    # Stage outside the CFG tree: abandoned staging files do not change
    # the enumerated CFG set. All paths are inside a private lab.
    fd, temp = tempfile.mkstemp(prefix=".stage-", dir=root)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
        sync(path.parent)
        if path.parent != root:
            sync(root)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def make_parents(path, base):
    require(path.is_relative_to(base))
    if path == base:
        return
    make_parents(path.parent, base)
    if not path.exists():
        path.mkdir(mode=0o700)
        sync(path.parent)
    require(path.is_dir() and not path.is_symlink())


def path_for(root, name):
    return root.joinpath(*ed.parts_for(name))


def validate_data(data):
    require(isinstance(data, dict) and len(data) <= ed.MAX_FILES)
    for name, raw in data.items():
        ed.parts_for(name)
        require(isinstance(raw, bytes) and len(raw) <= ed.MAX_BYTES)
        require(b"\x00" not in raw)
        raw.decode("utf-8")
    require(sum(map(len, data.values())) <= config_plan.MAX_TOTAL)


def read_bytes(root, name):
    return ed.read_config(root, name)[0].encode("utf-8")


def hash_data(data):
    return {name: ed.digest(raw) for name, raw in data.items()}


def workspace(root):
    require(root.name == "lab" and root.parent.name.startswith("x4-txn-lab-"))
    for path in (root.parent, root, root / "cfg", root / "before", root / "after"):
        st = path.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid()
                and not (st.st_mode & 0o077))
    require(root.resolve() == root)


def journal(root, state):
    raw = config_plan.canonical(state)
    require(len(raw) <= MAX_JOURNAL)
    atomic(root, root / "journal.json", raw)


def prepare(parent, original, proposed):
    validate_data(original)
    validate_data(proposed)
    require(original and proposed and set(proposed).issubset(original))
    require(len(proposed) <= ed.MAX_DRAFTS and sum(map(len, proposed.values())) <= config_plan.MAX_BUNDLE)
    require(all(original[p] != data for p, data in proposed.items()))
    root = parent / "lab"
    require(parent.name.startswith("x4-txn-lab-") and parent.resolve() == parent)
    st = parent.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid() and not (st.st_mode & 0o077))
    root.mkdir(mode=0o700)
    sync(parent)
    for part in ("cfg", "before", "after"):
        (root / part).mkdir(mode=0o700)
    sync(root)
    for folder, data in (("cfg", original), ("before", {p: original[p] for p in proposed}),
                         ("after", proposed)):
        base = root / folder
        for name, raw in sorted(data.items()):
            path = path_for(base, name)
            make_parents(path.parent, base)
            atomic(root, path, raw)
    state = {"schema": 1, "phase": "prepared", "original": hash_data(original),
             "proposed": hash_data(proposed)}
    journal(root, state)
    return root


def read_journal(root):
    workspace(root)
    fd = os.open(root / "journal.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        st = os.fstat(file.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_size <= MAX_JOURNAL)
        raw = file.read(MAX_JOURNAL + 1)
    require(len(raw) <= MAX_JOURNAL)
    state = json.loads(raw)
    require(isinstance(state, dict) and set(state) == {"schema", "phase", "original", "proposed"})
    require(type(state["schema"]) is int and state["schema"] == 1)
    require(state["phase"] in ("prepared", "applying", "committed", "restoring", "restored"))
    for key, maximum in (("original", ed.MAX_FILES), ("proposed", ed.MAX_DRAFTS)):
        data = state[key]
        require(isinstance(data, dict) and 1 <= len(data) <= maximum)
        for name, sha in data.items():
            ed.parts_for(name)
            require(isinstance(sha, str) and len(sha) == 64
                    and all(c in "0123456789abcdef" for c in sha))
    require(set(state["proposed"]).issubset(state["original"]))
    require(all(state["original"][p] != sha for p, sha in state["proposed"].items()))
    return state


def hashes(root):
    base = root / "cfg"
    seen = {}
    for directory, dirs, names in os.walk(base, followlinks=False):
        for d in dirs:
            require(not (Path(directory) / d).is_symlink())
        for name in names:
            p = (Path(directory) / name).relative_to(base).as_posix()
            require(len(seen) < ed.MAX_FILES)
            seen[p] = ed.read_config(base, p)[1]
    return seen


def check_payloads(root, state):
    for name, after in state["proposed"].items():
        require(ed.read_config(root / "before", name)[1] == state["original"][name])
        require(ed.read_config(root / "after", name)[1] == after)


def expected_after(state):
    return {**state["original"], **state["proposed"]}


def apply(root, after_replace=None):
    state = read_journal(root)
    require(state["phase"] == "prepared")
    check_payloads(root, state)
    require(hashes(root) == state["original"])
    state["phase"] = "applying"
    journal(root, state)
    for name in sorted(state["proposed"]):
        require(ed.read_config(root / "cfg", name)[1] == state["original"][name])
        atomic(root, path_for(root / "cfg", name), read_bytes(root / "after", name))
        if after_replace is not None:
            after_replace(name)
    require(hashes(root) == expected_after(state))
    state["phase"] = "committed"
    journal(root, state)


def recover(root):
    state = read_journal(root)
    check_payloads(root, state)
    actual = hashes(root)
    if state["phase"] == "committed":
        require(actual == expected_after(state))
        return "committed"
    if state["phase"] in ("prepared", "restored"):
        require(actual == state["original"])
        return state["phase"]
    require(set(actual) == set(state["original"]))
    # Check every file before changing any. Never overwrite an unexpected
    # edit, even in the lab. Only original/proposed hashes are accepted.
    for name, sha in actual.items():
        require(sha in (state["original"][name], state["proposed"].get(name)))
    state["phase"] = "restoring"
    journal(root, state)
    for name in sorted(state["proposed"], reverse=True):
        current = ed.read_config(root / "cfg", name)[1]
        if current == state["original"][name]:
            continue
        require(current == state["proposed"][name])
        atomic(root, path_for(root / "cfg", name), read_bytes(root / "before", name))
    require(hashes(root) == state["original"])
    state["phase"] = "restored"
    journal(root, state)
    return "restored"


def rehearse(original, proposed):
    # Exception leaves journal in applying phase; recovery reads it again.
    # Actual hard process termination is exercised in the separate CI test.
    class Interrupted(Exception):
        pass

    def interrupt(_):
        raise Interrupted()

    with tempfile.TemporaryDirectory(prefix="x4-txn-lab-") as directory:
        root = prepare(Path(directory), original, proposed)
        try:
            apply(root, interrupt)
        except Interrupted:
            pass
        else:
            raise TransactionError("Expected interruption did not occur")
        require(recover(root) == "restored")
        require(recover(root) == "restored")
        return {"scenario": "journal_recovery", "passed": True, "replaced": 1}
