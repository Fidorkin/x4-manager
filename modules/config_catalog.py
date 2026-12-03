"""Read-only catalog of configuration packages, grouped by model and edition.

Explicit Admin metadata takes precedence over the legacy filename convention.
Neither establishes authenticity. The existing
package store verifies payload hashes separately; no package is installed.
"""
import re

from modules import network_settings, public_api, package_store as store

MODELS = ("x4-pro", "x4-plus")
EDITIONS = ("stock", "mod", "unclassified")
NAME = re.compile(r"(x4-pro|x4-plus)-(stock|mod)-(cfg|macros)-(.+)\.(zip|cfg)", re.I)


def entry(pkg, model, release, release_version, local=None):
    if model not in MODELS:
        return None
    public_api._validate_package(pkg, model)
    if pkg["category"] not in ("configs", "macros") or not pkg["name"].lower().endswith((".zip", ".cfg")):
        return None
    if not store.valid_id(release) or not isinstance(release_version, str) or not public_api.VERSION.fullmatch(release_version):
        raise ValueError("Invalid release metadata")
    match = NAME.fullmatch(pkg["name"])
    edition = "unclassified"
    if match:
        declared_model, declared_edition, category, version, _ = match.groups()
        if (declared_model.lower() == model and version == pkg["version"]
                and (category.lower() == "cfg") == (pkg["category"] == "configs")):
            edition = declared_edition.lower()
    edition_source = "filename" if edition != "unclassified" else "unknown"
    if pkg.get("edition") is not None:
        edition, edition_source = pkg["edition"], "admin"
    result = {"name": pkg["name"], "model": model, "edition": edition,
              "edition_source": edition_source,
              "category": pkg["category"], "version": pkg["version"],
              "release": release, "release_version": release_version,
              "package_id": pkg["id"], "sha256": pkg["sha256"],
              "size_bytes": pkg["size_bytes"], "description": pkg["description"],
              "source": "local" if local is not None else "online",
              "local_key": local.get("key") if local is not None else None,
              "size_ok": local.get("size_ok") is True if local is not None else None,
              "payload_verified": False, "factory_origin_verified": False,
              "can_install": False}
    return result


def group(items):
    groups = []
    for model in MODELS:
        editions = []
        for edition in EDITIONS:
            rows = [p for p in items if p["model"] == model and p["edition"] == edition]
            # Preserve publication ordering within each edition. Neither the
            # largest release ID nor a version string proves a latest safe CFG.
            rows.sort(key=lambda p: (p["release"], p["package_id"]), reverse=True)
            editions.append({"edition": edition, "items": rows})
        groups.append({"model": model, "editions": editions})
    return groups


def local():
    items, damaged = [], 0
    for record in store.inventory()["items"]:
        if record.get("damaged"):
            damaged += 1
            continue
        try:
            row = entry(record["package"], record["model"], record["release"],
                        record["release_version"], record)
            if row is not None:
                items.append(row)
        except (ValueError, KeyError, TypeError, public_api.APIError):
            damaged += 1
    return {"groups": group(items), "damaged": damaged, "source": "local",
            "before": None, "can_install": False}


def online(before=None):
    settings = network_settings.load_settings()
    if not settings["online"]:
        raise store.StoreError("offline", 403)
    model = settings["model"]
    if model not in MODELS:
        raise store.StoreError("select_model", 409)
    if before is not None and not store.valid_id(before):
        raise store.StoreError("invalid_settings")
    page = public_api.get_updates(model, before=before)
    store.still_online(model)
    items = []
    for release in page["items"]:
        for pkg in release["packages"]:
            row = entry(pkg, model, release["id"], release["version"])
            if row is not None:
                items.append(row)
    return {"groups": group(items), "source": "online", "model": model,
            "enabled": page["enabled"], "before": page["before"], "can_install": False}
