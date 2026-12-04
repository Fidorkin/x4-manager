import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from modules import config_bundle as b, package_import as imp, package_store as store
from scripts.build_config_bundle import build

PKG = {"name": "x4-pro-mod-cfg-1.0.0.zip", "model": "x4-pro", "edition": "mod",
       "category": "configs", "version": "1.0.0"}
FILES = {"printer.cfg": b"[printer]\n", "macros/HOME.cfg": b"[gcode_macro HOME]\n"}


def encode():
    return b.encode("x4-pro", "mod", "configs", "1.0.0", FILES)


def rewrite(raw, changes):
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(target, "w") as out:
        for name in source.namelist():
            out.writestr(name, changes.get(name, source.read(name)))
    return target.getvalue()


class ConfigBundleTest(unittest.TestCase):
    def test_roundtrip(self):
        manifest, entries = b.parse(encode(), PKG)
        self.assertEqual(entries, {p: d.decode() for p, d in FILES.items()})
        self.assertEqual(manifest["version"], "1.0.0")
        self.assertEqual(encode(), encode())

    def test_package_mismatch(self):
        for key, value in (("model", "x4-plus"), ("edition", "stock"),
                           ("category", "macros"), ("version", "2.0.0")):
            with self.subTest(key=key), self.assertRaises(store.StoreError):
                b.parse(encode(), {**PKG, key: value})

    def test_tampered_file(self):
        with self.assertRaises(store.StoreError):
            b.parse(rewrite(encode(), {"printer.cfg": b"[printer]\n# tampered"}), PKG)

    def test_manifest_duplicate_key(self):
        raw = encode()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            manifest = archive.read("manifest.json")
        with self.assertRaises(store.StoreError):
            b.parse(rewrite(raw, {"manifest.json": b'{"schema":1,' + manifest[1:]}), PKG)

    def test_unlisted_file(self):
        target = io.BytesIO(encode())
        with zipfile.ZipFile(target, "a") as archive:
            archive.writestr("extra.cfg", "extra")
        with self.assertRaises(store.StoreError):
            b.parse(target.getvalue(), PKG)

    def test_bad_paths(self):
        for path in ("../escape.cfg", "C:/bad.cfg", "/root.cfg", "a.txt", "a/../bad.cfg"):
            with self.subTest(path=path), self.assertRaises(store.StoreError):
                b.encode("x4-pro", "mod", "configs", "1.0.0", {path: b"bad"})

    def test_case_collision(self):
        with self.assertRaises(store.StoreError):
            b.encode("x4-pro", "mod", "configs", "1.0.0",
                     {"A.cfg": b"one", "a.cfg": b"two"})

    def test_invalid_utf8(self):
        with self.assertRaises(store.StoreError):
            b.encode("x4-pro", "mod", "configs", "1.0.0", {"bad.cfg": b"\xff"})

    def test_import_adapter(self):
        entries, summary = imp.parse_with_info(PKG, encode())
        self.assertIn("printer.cfg", entries)
        self.assertTrue(summary["manifest_verified"])
        self.assertFalse(summary["factory_origin_verified"])
        self.assertFalse(summary["can_install"])

    def test_legacy_and_broken_manifest(self):
        entries, summary = imp.parse_with_info({"name": "old.cfg"}, b"[printer]\n")
        self.assertFalse(summary["manifest_verified"])
        self.assertEqual(summary["format"], "legacy")
        with self.assertRaises(store.StoreError):
            imp.parse_with_info(PKG, rewrite(encode(), {"manifest.json": b"{}"}))

    def test_builder_explicit_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "printer.cfg").write_bytes(FILES["printer.cfg"])
            (root / "excluded.cfg").write_text("not selected")
            target = build(root, ["printer.cfg"], "x4-pro", "mod", "configs", "1.0.0", root / "out")
            self.assertEqual(set(b.parse(target.read_bytes(), PKG)[1]), {"printer.cfg"})
            with self.assertRaises(FileExistsError):
                build(root, ["printer.cfg"], "x4-pro", "mod", "configs", "1.0.0", root / "out")

    def test_builder_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "real.cfg").write_bytes(b"test")
            (root / "link.cfg").symlink_to(root / "real.cfg")
            with self.assertRaises(Exception) as err:
                build(root, ["link.cfg"], "x4-pro", "mod", "configs", "1.0.0", root / "out")
            self.assertEqual(getattr(err.exception, "code", None), "config_file_unavailable")
