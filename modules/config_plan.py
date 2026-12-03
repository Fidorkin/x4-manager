"""Build and recheck a bounded configuration change plan. No live writes."""
import hashlib
import io
import json
import zipfile

from modules import config_editor as ed, config_check, network_settings, hardware

MAX_TOTAL = 8 * 1024**2
MAX_BUNDLE = 2 * 1024**2


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def scan():
    listing = ed.list_configs()
    root, main = ed.config_root()
    if listing["truncated"] or str(root) != listing["root"] or main != listing["main"]:
        raise ed.EditorError("plan_incomplete", 409)
    model = network_settings.load_settings()["model"]
    identity = hardware.load_passport()
    # Record the saved passport, not an assertion of physical compatibility.
    passport_hash = ed.digest(canonical(identity)) if identity else None
    originals, changes, payloads = [], [], {}
    total, changed_bytes = 0, 0
    for item in listing["items"]:
        name = item["path"]
        if not item["editable"]:
            raise ed.EditorError("plan_incomplete", 409)
        text, sha = ed.read_config(root, name)
        total += len(text.encode("utf-8"))
        if total > MAX_TOTAL:
            raise ed.EditorError("plan_incomplete", 409)
        draft = ed.load_draft(root, name)
        rev = ed.revision(draft)
        originals.append({"path": name, "sha256": sha, "revision": rev})
        if draft is None:
            continue
        if draft["base_sha"] != sha:
            raise ed.EditorError("draft_stale", 409)
        if draft["text"] == text:
            continue
        raw = draft["text"].encode("utf-8")
        changed_bytes += len(raw)
        if changed_bytes > MAX_BUNDLE:
            raise ed.EditorError("plan_incomplete", 409)
        changes.append({"path": name, "before_sha256": sha,
                        "after_sha256": ed.digest(raw), "size_bytes": len(raw)})
        payloads[name] = raw
    # A missing original must not silently disappear from the plan.
    # Inventory all saved draft records for this configuration root.
    if ed.DRAFT_DIR.exists():
        records = list(ed.DRAFT_DIR.glob("*.json"))
        if len(records) > ed.MAX_DRAFTS:
            raise ed.EditorError("plan_incomplete", 409)
        known = {x["path"] for x in originals}
        for path in records:
            try:
                if path.is_symlink() or path.stat().st_size > ed.MAX_BYTES * 8:
                    raise ValueError()
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError()
                if data.get("root") == str(root):
                    name = data["path"]
                    if name not in known or ed.draft_path(root, name) != path:
                        raise ValueError()
            except (OSError, ValueError, KeyError, TypeError):
                raise ed.EditorError("plan_incomplete", 409)
    manifest = {"schema": 1, "model": model, "root": str(root), "main": main,
                "passport_sha256": passport_hash, "source_files": originals, "changes": changes}
    return manifest, payloads


def build():
    # Serialize Manager's own draft modifications while taking the two scans.
    # External writers are not locked; double-check detects observed changes only.
    with ed.draft_lock():
        manifest, payloads = scan()
        check = config_check.inspect_configs(True)
        second, _ = scan()
        if manifest != second:
            raise ed.EditorError("config_changed", 409)
    included = set(check["files"])
    reasons = []
    if not manifest["model"]:
        reasons.append("select_model")
    if manifest["passport_sha256"] is None:
        reasons.append("passport_missing")
    if not manifest["changes"]:
        reasons.append("plan_empty")
    if not check["passed"] or check["issues"]:
        reasons.append("preflight_structure")
    if any(c["path"] not in included for c in manifest["changes"]):
        reasons.append("plan_not_included")
    token = ed.digest(canonical({"manifest": manifest, "reasons": reasons}))
    return {"manifest": manifest, "token": token, "reasons": reasons,
            "can_export": not reasons, "can_apply": False}, payloads


def report():
    return build()[0]


def verify(token):
    result, payloads = build()
    if not isinstance(token, str) or token != result["token"]:
        raise ed.EditorError("plan_changed", 409)
    return result, payloads


def export(token):
    result, payloads = verify(token)
    if not result["can_export"]:
        raise ed.EditorError("plan_blocked", 409)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        # Relative paths only; all paths previously validated by ed.read_config.
        archive.writestr("manifest.json", canonical(result["manifest"]))
        for name, raw in sorted(payloads.items()):
            archive.writestr("drafts/" + name, raw)
    buffer.seek(0)
    return buffer
