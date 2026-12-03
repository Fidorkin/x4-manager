"""Conservative static inspection of CFG include trees. Never executes templates."""
import fnmatch
import posixpath
import re
from pathlib import PurePosixPath

from modules import config_editor as ed

MAX_TOTAL = 4 * 1024**2
MAX_VISITS = 400
MAX_DEPTH = 24
MAX_ISSUES = 200
HEADER = re.compile(r"^\[([^\]\r\n]+)\]\s*(?:[#;].*)?$")


def inspect_configs(use_drafts=False):
    listing = ed.list_configs()
    root, main = ed.config_root()
    if str(root) != listing["root"] or main != listing["main"]:
        raise ed.EditorError("config_changed", 409)
    names = {item["path"] for item in listing["items"]}
    issues, visited, sections, hashes = [], [], {}, {}
    total = 0

    def issue(code, path, line=0, detail="", level="error"):
        if len(issues) < MAX_ISSUES:
            issues.append({"code": code, "path": path, "line": line,
                           "detail": detail, "level": level})

    def expand(pattern, source):
        # Relative paths only, no parent traversal, hidden files or symlinks.
        if (not pattern or pattern.startswith("/") or "\\" in pattern
                or any(p in ("", ".", "..") or p.startswith(".") for p in pattern.split("/"))
                or "**" in pattern or len(pattern) > 512):
            return None
        parent = posixpath.dirname(source)
        target = posixpath.join(parent, pattern)
        chunks = target.split("/")
        return sorted(n for n in names
                      if len(n.split("/")) == len(chunks)
                      and all(fnmatch.fnmatchcase(a, b) for a, b in zip(n.split("/"), chunks)))

    def visit(name, stack):
        nonlocal total
        if name in stack:
            issue("check_cycle", name, detail=" -> ".join(stack + [name]))
            return
        if len(stack) >= MAX_DEPTH or len(visited) >= MAX_VISITS:
            issue("check_limit", name)
            return
        if name in visited:
            issue("check_repeated_include", name, level="warning")
            return
        visited.append(name)
        try:
            text, sha = ed.read_config(root, name)
            draft = ed.load_draft(root, name) if use_drafts else None
            if draft:
                if draft["base_sha"] != sha:
                    issue("draft_stale", name)
                text = draft["text"]
            total += len(text.encode("utf-8"))
            if total > MAX_TOTAL:
                issue("check_limit", name)
                return
            hashes[name] = sha
        except ed.EditorError as exc:
            issue(exc.code, name)
            return
        current = None
        # Do not interpret indented G-code/Jinja lines as section headers.
        # This is deliberately not Klipper's parser.
        for number, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", ";")) or line[:1].isspace():
                continue
            if not line.startswith("["):
                continue
            match = HEADER.fullmatch(line)
            if not match:
                issue("check_header", name, number)
                continue
            current = match.group(1).strip()
            if current.lower().startswith("include "):
                pattern = current[8:].strip()
                matches = expand(pattern, name)
                if matches is None:
                    issue("check_include_unsupported", name, number, pattern)
                elif not matches:
                    issue("check_include_missing", name, number, pattern)
                else:
                    for child in matches:
                        if total > MAX_TOTAL or len(visited) >= MAX_VISITS:
                            issue("check_limit", name, number)
                            break
                        visit(child, stack + [name])
            else:
                key = current.casefold()
                if key in sections:
                    issue("check_duplicate_section", name, number, current, "warning")
                else:
                    sections[key] = (name, number)

    if listing["truncated"]:
        issue("check_limit", main)
    visit(main, [])
    # Detect a live edit during inspection (not a lock against external writers).
    for name, old_sha in hashes.items():
        try:
            if ed.read_config(root, name)[1] != old_sha:
                issue("config_changed", name)
        except ed.EditorError as exc:
            issue(exc.code, name)
    required = ("printer", "mcu", "stepper_x", "stepper_y", "stepper_z")
    for section in required:
        if section not in sections:
            issue("check_required_section", main, detail=section, level="warning")
    if len(issues) >= MAX_ISSUES:
        issues[-1] = {"code": "check_limit", "path": main, "line": 0,
                      "detail": "", "level": "error"}
    return {"main": main, "files": visited, "sections": len(sections),
            "macros": sum(k.startswith("gcode_macro ") for k in sections),
            "issues": issues, "use_drafts": use_drafts,
            "passed": not any(i["level"] == "error" for i in issues),
            "klipper_validated": False, "can_apply": False}
