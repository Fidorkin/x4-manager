"""Local read-only Klipper file access and separate, non-executable drafts."""
import difflib
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from modules import hardware

DRAFT_DIR = Path(__file__).resolve().parent.parent / "config" / "drafts"
MAX_BYTES = 256 * 1024
MAX_FILES = 400
MAX_DRAFTS = 100
MAX_DEPTH = 8
MAX_ENTRIES = 4000
MACRO = re.compile(r"^\s*\[gcode_macro\s+([^\]\r\n]+)\]\s*(?:[#;].*)?$", re.M | re.I)


class EditorError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def config_root():
    info = hardware.moonraker("/printer/info")
    name = info.get("config_file")
    if not isinstance(name, str) or not name:
        raise EditorError("config_unavailable", 503)
    path = Path(name)
    if not path.is_absolute() or path.suffix.lower() != ".cfg":
        raise EditorError("config_unavailable", 503)
    try:
        # Trust only the root reported by local Moonraker, never browser paths.
        root = path.parent.resolve(strict=True)
        if root == Path("/") or not root.is_dir():
            raise OSError("invalid configuration root")
        return root, path.name
    except (OSError, RuntimeError):
        raise EditorError("config_unavailable", 503)


def parts_for(name):
    if (not isinstance(name, str) or not 1 <= len(name) <= 512
            or "\\" in name or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise EditorError("invalid_config_path")
    parts = name.split("/")
    if (len(parts) > MAX_DEPTH + 1 or any(not p or p.startswith(".") for p in parts)
            or not parts[-1].lower().endswith(".cfg")):
        raise EditorError("invalid_config_path")
    return parts


def read_config(root, name):
    parts = parts_for(name)
    fd = None
    try:
        # Walk with openat and O_NOFOLLOW: do not follow a symlink even
        # if a directory is replaced between validation and opening.
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file_fd, "rb") as file:
            st = os.fstat(file.fileno())
            if not stat.S_ISREG(st.st_mode):
                raise EditorError("invalid_config_path")
            if st.st_size > MAX_BYTES:
                raise EditorError("config_too_large", 413)
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise EditorError("config_too_large", 413)
        try:
            text = data.decode("utf-8")
        except UnicodeError:
            raise EditorError("config_not_utf8", 422)
        if "\x00" in text:
            raise EditorError("config_not_utf8", 422)
        return text, digest(data)
    except OSError:
        raise EditorError("config_file_unavailable", 404)
    finally:
        if fd is not None:
            os.close(fd)


def list_configs():
    root, main = config_root()
    items, seen, truncated = [], 0, False
    # Do not recurse into symlinked directories or hidden folders.
    for directory, dirs, names in os.walk(root, followlinks=False):
        depth = len(Path(directory).relative_to(root).parts)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and not (Path(directory) / d).is_symlink()) if depth < MAX_DEPTH else []
        seen += len(dirs) + len(names)
        for name in sorted(names):
            if len(items) >= MAX_FILES or seen > MAX_ENTRIES:
                truncated = True
                break
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            try:
                parts_for(rel)
                st = path.lstat()
                if not stat.S_ISREG(st.st_mode):
                    continue
                items.append({"path": rel, "size": st.st_size,
                              "editable": st.st_size <= MAX_BYTES})
            except (OSError, EditorError):
                continue
        if truncated or seen > MAX_ENTRIES:
            truncated = True
            break
    items.sort(key=lambda i: (i["path"] != main, i["path"].casefold()))
    return {"root": str(root), "main": main, "items": items, "truncated": truncated}


def draft_path(root, name):
    parts_for(name)
    key = digest((str(root) + "\x00" + name).encode("utf-8"))
    return DRAFT_DIR / (key + ".json")


def load_draft(root, name):
    path = draft_path(root, name)
    try:
        if path.stat().st_size > MAX_BYTES * 8:
            raise EditorError("draft_invalid", 409)
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("path") != name
                or data.get("root") != str(root)
                or not isinstance(data.get("base_sha"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", data["base_sha"])
                or not isinstance(data.get("text"), str)
                or len(data["text"].encode("utf-8")) > MAX_BYTES):
            raise EditorError("draft_invalid", 409)
        return data
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeError):
        raise EditorError("draft_invalid", 409)


def revision(draft):
    if draft is None:
        return None
    return digest(json.dumps(draft, sort_keys=True, ensure_ascii=False).encode("utf-8"))


@contextmanager
def draft_lock():
    DRAFT_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (DRAFT_DIR / ".lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def make_diff(original, modified):
    # Bound work for unusually long or line-heavy configs.
    a, b = original.splitlines(keepends=True), modified.splitlines(keepends=True)
    if len(a) + len(b) > 8000:
        return None
    return "".join(difflib.unified_diff(a, b, fromfile="current", tofile="draft", n=3))


def document(root, name):
    original, sha = read_config(root, name)
    draft = load_draft(root, name)
    text = draft["text"] if draft else original
    return {"path": name, "root": str(root), "current": original, "text": text,
            "base_sha": sha, "revision": revision(draft), "has_draft": draft is not None,
            "stale": draft is not None and draft["base_sha"] != sha,
            "macros": MACRO.findall(text), "diff": make_diff(original, text)}


def get_document(name):
    root, _ = config_root()
    return document(root, name)


def change_draft(data):
    if not isinstance(data, dict):
        raise EditorError("invalid_settings")
    name, action = data.get("path"), data.get("action")
    parts_for(name)
    if action not in ("save", "discard"):
        raise EditorError("invalid_settings")
    root, _ = config_root()
    if data.get("root") != str(root):
        raise EditorError("config_changed", 409)
    with draft_lock():
        original, sha = read_config(root, name)
        previous = load_draft(root, name)
        if data.get("revision") != revision(previous):
            raise EditorError("config_changed", 409)
        path = draft_path(root, name)
        if action == "discard":
            if previous is not None:
                path.unlink()
        else:
            if data.get("base_sha") != sha or (previous and previous["base_sha"] != sha):
                raise EditorError("config_changed", 409)
            text = data.get("text")
            if not isinstance(text, str) or "\x00" in text:
                raise EditorError("invalid_settings")
            try:
                if len(text.encode("utf-8")) > MAX_BYTES:
                    raise EditorError("config_too_large", 413)
            except UnicodeError:
                raise EditorError("invalid_settings")
            if previous is None and sum(1 for _ in DRAFT_DIR.glob("*.json")) >= MAX_DRAFTS:
                raise EditorError("draft_limit", 409)
            draft = {"root": str(root), "path": name, "base_sha": sha, "text": text}
            fd, temp = tempfile.mkstemp(prefix=".draft-", dir=DRAFT_DIR)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    json.dump(draft, file, ensure_ascii=False)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temp, path)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
        return document(root, name)
