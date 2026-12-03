import hashlib
import io
import json
import unittest
import zipfile

from app import app
from modules import firmware_bundle as fw, package_store as store


def manifest():
    return {"schema": 1, "kind": "x4-primary-mcu", "model": "x4-plus",
            "version": "1.0.0", "mcu_type": "test-mcu", "board_revision": "test-revision",
            "bootloader": "test-loader", "usb_vid": "1234", "usb_pid": "abcd",
            "klipper_version": "test-version", "image_sha256": hashlib.sha256(b"test").hexdigest(),
            "image_size": 4}


def archive(m, extra=None):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("manifest.json", json.dumps(m))
        z.writestr("firmware.bin", b"test")
        if extra:
            z.writestr(extra, b"extra")
    return data.getvalue()


PKG = {"model": "x4-plus", "version": "1.0.0"}


class FirmwareBundleTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(fw.parse(archive(manifest()), PKG), manifest())

    def test_wrong_model_or_version(self):
        for key, value in (("model", "x4-pro"), ("version", "2.0.0")):
            m = {**manifest(), key: value}
            with self.assertRaises(store.StoreError):
                fw.parse(archive(m), PKG)

    def test_wrong_hash(self):
        with self.assertRaises(store.StoreError):
            fw.parse(archive({**manifest(), "image_sha256": "0"*64}), PKG)

    def test_extra_path(self):
        with self.assertRaises(store.StoreError):
            fw.parse(archive(manifest(), "../bad"), PKG)

    def test_missing_revision(self):
        m = manifest()
        del m["board_revision"]
        with self.assertRaises(store.StoreError):
            fw.parse(archive(m), PKG)

    def test_matching_observations_never_authorize(self):
        identity = {"status": "identity_match", "snapshot": {"primary":
                    {"vid": "1234", "pid": "abcd", "serial": "test"}}}
        live = {"state": "ready", "klipper_version": "test-version",
                "controllers": [{"name": "mcu", "type": "test-mcu"}]}
        r = fw.compare(manifest(), identity, live, "x4-plus")
        self.assertTrue(r["metadata_match"])
        self.assertFalse(r["can_flash"])
        self.assertFalse(r["hardware_compatible"])
        self.assertEqual([c["state"] for c in r["checks"][-2:]], ["fw_unknown", "fw_unknown"])

    def test_no_observation_blocks(self):
        r = fw.compare(manifest(), {}, {}, "x4-plus")
        self.assertFalse(r["metadata_match"])
        self.assertFalse(r["can_flash"])

    def test_cross_site(self):
        r = app.test_client().post("/api/device/firmware/inspect", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)
