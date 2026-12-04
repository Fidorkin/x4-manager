"""Read-only version comparisons; no inferred installed firmware/profile version."""
import re
from datetime import datetime, timezone

from modules import config_editor as ed, config_catalog, manager_bundle, network_settings, package_import, package_status, package_store as store

NUMERIC = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}")


def now():
    return datetime.now(timezone.utc).isoformat()


def version_tuple(v):
    return tuple(map(int, v.split("."))) if isinstance(v, str) and NUMERIC.fullmatch(v) else None


def relation(current, candidate):
    a, b = version_tuple(current), version_tuple(candidate)
    if a is None or b is None:
        return "version_unknown"
    return "version_newer" if b > a else "version_older" if b < a else "version_same"


def manager_candidate(pkg, current):
    name = pkg.get("name")
    match = manager_bundle.NAME.fullmatch(name) if isinstance(name, str) else None
    if pkg.get("category") == "other" and match and match[1] == pkg.get("version"):
        return relation(current, pkg["version"])
    return "version_unknown"


def annotate(page, current):
    # Compare only the running Manager version with explicitly named Manager
    # packages. A larger package version is not a compatibility assessment.
    return {**page, "items": [
        {**release, "packages": [
            {**pkg, "version_comparison": manager_candidate(pkg, current)}
            for pkg in release["packages"]]}
        for release in page["items"]]}


def local(current):
    model = network_settings.load_settings()["model"]
    candidates = []
    for record in store.inventory()["items"]:
        if record.get("damaged") or record.get("model") != model:
            continue
        pkg = record["package"]
        if pkg["category"] not in ("configs", "macros") or not record["size_ok"]:
            continue
        row = config_catalog.entry(pkg, model, record["release"], record["release_version"], record)
        if row is not None:
            candidates.append({"key": record["key"], "name": pkg["name"], "version": pkg["version"],
                               "category": pkg["category"], "edition": row["edition"],
                               "release_version": record["release_version"]})
    return {"model": model, "manager_version": current, "candidates": candidates,
            "configuration_version": None, "macros_version": None,
            "firmware_package_version": None, "display_package_version": None,
            "can_install": False}


def compare(key):
    with store.locked():
        record, entries = package_import.read_package(key)
        model = record["model"]
        bundle = record["bundle"]
        pkg = record["package"]
        root, main = ed.config_root()
        rows = []
        observed = {}
        for path, text in sorted(entries.items()):
            expected = ed.digest(text.encode("utf-8"))
            try:
                _, actual = ed.read_config(root, path)
                observed[path] = actual
                state = "version_file_match" if actual == expected else "version_file_diff"
            except ed.EditorError:
                state = "version_file_unknown"
            rows.append({"path": path, "state": state})
        # Re-read observed files; detect changes during this comparison, not
        # subsequent external edits. No attempt to claim a simultaneous snapshot.
        stable = True
        for path, actual in observed.items():
            try:
                if ed.read_config(root, path)[1] != actual:
                    stable = False
            except ed.EditorError:
                stable = False
        if ed.config_root() != (root, main) or network_settings.load_settings()["model"] != model:
            raise store.StoreError("package_changed", 409)
        if not stable:
            outcome = "version_observation_changed"
        elif any(row["state"] == "version_file_diff" for row in rows):
            outcome = "version_content_diff"
        elif any(row["state"] == "version_file_unknown" for row in rows):
            outcome = "version_content_unknown"
        elif rows and all(row["state"] == "version_file_match" for row in rows):
            outcome = "version_content_match"
        else:
            outcome = "version_content_unknown"
        distribution = package_status.public(package_status.load(key, record))
        return {"key": key, "model": model, "name": pkg["name"], "version": pkg["version"],
                "category": pkg["category"], "manifest_verified": bundle["manifest_verified"],
                "files": rows, "outcome": outcome, "checked_at": now(),
                "revoked": distribution["revoked"], "disk_files_only": True,
                "installed_version_verified": False, "loaded_config_verified": False,
                "can_install": False}
