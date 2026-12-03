import hashlib
import io
import json
import unittest
import zipfile
from app import app
from modules import display_bundle as d, package_store as store


PKG = {"model": "x4-plus", "version": "1.0.0"}


def manifest():
    return {"schema": 1, "kind": "x4-display-interface", "model": "x4-plus",
            "version": "1.0.0", "service": "makerbase-client",
            "architecture": "aarch64", "os_id": "debian", "os_version": "12",
            "host_board": "test-board", "screen_model": "test-screen",
            "resolution": "800x480", "files": {}}


def bundle(m=None, files=None, wrong_hash=False):
    m = manifest() if m is None else dict(m)
    files = {"payload/ui.dat": b"test"} if files is None else files
    m["files"] = {p: {"size": len(v), "sha256": hashlib.sha256(v).hexdigest()}
                  for p, v in files.items()}
    if wrong_hash:
        m["files"][next(iter(files))]["sha256"] = "0"*64
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("manifest.json", json.dumps(m))
        for p, v in files.items():
            z.writestr(p, v)
    return raw.getvalue()


class DisplayBundleTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(d.parse(bundle(), PKG)["service"], "makerbase-client")

    def test_wrong_hash(self):
        with self.assertRaises(store.StoreError):
            d.parse(bundle(wrong_hash=True), PKG)

    def test_bad_paths(self):
        for name in ("../file", "payload/../file", "/payload/file", "payload/.hidden", "outside"):
            with self.subTest(name=name), self.assertRaises(store.StoreError):
                d.parse(bundle(files={name: b"x"}), PKG)

    def test_collisions(self):
        for files in ({"payload/UI": b"x", "payload/ui": b"y"},
                      {"payload/file": b"x", "payload/file/child": b"y"}):
            with self.assertRaises(store.StoreError):
                d.parse(bundle(files=files), PKG)

    def test_wrong_metadata(self):
        for field, value in (("model", "x4-pro"), ("version", "2.0.0"), ("service", "ssh"),
                             ("resolution", "unknown")):
            with self.subTest(field=field), self.assertRaises(store.StoreError):
                d.parse(bundle({**manifest(), field: value}), PKG)

    def test_metadata_match_does_not_authorize(self):
        m = manifest()
        system = {k: m[k] for k in ("architecture", "os_id", "os_version", "host_board")}
        r = d.compare(m, "x4-plus", {"status": "identity_match"}, system,
                      {"services": [{"name": "makerbase-client", "LoadState": "loaded",
                                     "ActiveState": "active"}]})
        self.assertTrue(r["metadata_match"])
        self.assertFalse(r["can_install"])
        self.assertEqual([x["state"] for x in r["checks"][-2:]], ["fw_unknown", "fw_unknown"])

    def test_missing_observations(self):
        r = d.compare(manifest(), "x4-plus", {}, {}, {})
        self.assertFalse(r["metadata_match"])
        self.assertFalse(r["can_install"])

    def test_cross_site(self):
        r = app.test_client().post("/api/device/display/inspect", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)
