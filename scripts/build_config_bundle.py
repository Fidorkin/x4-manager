#!/usr/bin/env python3
"""Build a reviewable config package from explicitly selected source CFGs.

Run on a trusted development checkout, not on the active printer config.
Inspect files for serials, secrets, hardware assumptions and licensing first.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules import config_bundle as bundle, config_editor as ed


def build(root, paths, model, edition, category, version, output):
    if not 1 <= len(paths) <= bundle.MAX_FILES or len(paths) != len(set(paths)):
        bundle.fail()
    root = root.resolve(strict=True)
    if root == Path("/"):
        bundle.fail()
    files = {}
    for path in paths:
        if not bundle.valid_path(path):
            bundle.fail()
        text, digest = ed.read_config(root, path)
        data = text.encode("utf-8")
        if hashlib.sha256(data).hexdigest() != digest:
            bundle.fail()
        files[path] = data
    raw = bundle.encode(model, edition, category, version, files)
    # Read each selected file again to detect changes during capture.
    for path, data in files.items():
        if ed.read_config(root, path)[1] != hashlib.sha256(data).hexdigest():
            bundle.fail("package_changed", 409)
    label = "cfg" if category == "configs" else "macros"
    name = f"{model}-{edition}-{label}-{version}.zip"
    pkg = {"name": name, "model": model, "edition": edition, "category": category,
           "version": version, "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    bundle.parse(raw, pkg)
    output.mkdir(parents=True, exist_ok=True)
    target = output / name
    with target.open("xb") as file:
        file.write(raw)
    print(json.dumps(pkg, sort_keys=True))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--file", dest="paths", action="append", required=True)
    parser.add_argument("--model", choices=bundle.MODELS, required=True)
    parser.add_argument("--edition", choices=bundle.EDITIONS, required=True)
    parser.add_argument("--category", choices=bundle.CATEGORIES, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(**vars(args))
