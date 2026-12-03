#!/usr/bin/env python3
"""Build a deterministic source ZIP from an explicit committed revision.

Run on a trusted development checkout, not on the running printer.
"""
import argparse
import ast
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from modules.manager_bundle import allowed, REQUIRED, MAX_MEMBERS, MAX_MEMBER, MAX_EXPANDED, version_tuple


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def build(ref, output):
    commit = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    entries = git("ls-tree", "-r", "-z", commit).split(b"\0")
    files = {}
    for entry in entries:
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        path = name.decode("utf-8")
        if not allowed(path):
            continue
        if mode not in ("100644", "100755") or kind != "blob":
            raise ValueError("Nonregular source: " + path)
        data = git("cat-file", "blob", oid)
        if len(data) > MAX_MEMBER:
            raise ValueError("Oversized source: " + path)
        files[path] = data
    if not REQUIRED.issubset(files) or not any(p.startswith("tests/test_") for p in files):
        raise ValueError("Incomplete source")
    tree = ast.parse(files["app.py"].decode("utf-8"))
    versions = [n.value.value for n in tree.body
                if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets)]
    if len(versions) != 1:
        raise ValueError("Missing version")
    version = versions[0]
    version_tuple(version)
    manifest = {"schema": 1, "kind": "x4-manager", "version": version,
                "commit": commit, "files": {p: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                                            for p, data in sorted(files.items())}}
    files["manifest.json"] = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    if (len(files) > MAX_MEMBERS or len(files["manifest.json"]) > MAX_MEMBER
            or sum(map(len, files.values())) > MAX_EXPANDED):
        raise ValueError("Bundle limit exceeded")
    output.mkdir(parents=True, exist_ok=True)
    target = output / ("x4-manager-" + version + ".zip")
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path, data in sorted(files.items()):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print("File:", target)
    print("Commit:", commit)
    print("Size:", target.stat().st_size)
    print("SHA-256:", digest)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ref", required=True, help="Trusted commit or tag")
    parser.add_argument("--output", type=Path, default=Path("release-output"))
    args = parser.parse_args()
    build(args.ref, args.output)
