import hashlib
import io
import json
import unittest
import zipfile
from unittest.mock import patch
from app import app
from modules import manager_bundle as bundle, package_store as store


def make_bundle(version="0.15.0", extra=None, corrupt=False):
    files = {path: b"" for path in bundle.REQUIRED}
    files.update({"app.py": ('VERSION = "' + version + '"\n').encode(),
                  "static/locales/ru.json": b"{}", "static/locales/en.json": b"{}",
                  "tests/test_sample.py": b"import unittest\n"})
    if extra:
        files.update(extra)
    manifest = {"schema": 1, "kind": "x4-manager", "version": version,
                "commit": "a" * 40, "files": {p: {"size": len(d), "sha256": hashlib.sha256(d).hexdigest()}
                                             for p, d in files.items()}}
    if corrupt:
        manifest["files"]["app.py"]["sha256"] = "0" * 64
    files["manifest.json"] = json.dumps(manifest).encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for p, data in files.items():
            archive.writestr(p, data)
    return buffer.getvalue()


class ManagerBundleTest(unittest.TestCase):
    def test_valid(self):
        r = bundle.parse(make_bundle(), "0.14.0", "0.15.0")
        self.assertTrue(r["syntax_checked"])
        self.assertFalse(r["can_install"])
        self.assertFalse(r["tests_executed"])

    def test_old_version(self):
        with self.assertRaises(store.StoreError):
            bundle.parse(make_bundle("0.9.0"), "0.14.0", "0.9.0")

    def test_hash(self):
        with self.assertRaises(store.StoreError):
            bundle.parse(make_bundle(corrupt=True), "0.14.0", "0.15.0")

    def test_paths(self):
        for name in ("../escape.py", "config/auth.json", "venv/bin/python", "scripts/run.sh"):
            with self.subTest(name=name), self.assertRaises(store.StoreError):
                bundle.parse(make_bundle(extra={name: b"x"}), "0.14.0", "0.15.0")

    def test_invalid_python(self):
        with self.assertRaises(store.StoreError):
            bundle.parse(make_bundle(extra={"modules/bad.py": b"def broken("}), "0.14.0", "0.15.0")

    def test_manifest_version(self):
        with self.assertRaises(store.StoreError):
            bundle.parse(make_bundle(), "0.14.0", "0.16.0")

    def test_cross_site(self):
        r = app.test_client().post("/api/packages/manager", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)
