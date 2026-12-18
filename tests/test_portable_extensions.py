"""Offline regression for the packaged installer. No system integrations run."""
import base64
import hashlib
import io
import json
from pathlib import Path
import runpy
import shutil
import tarfile
import tempfile
import unittest


def unpack(data):
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {member.name: archive.extractfile(member).read()
                for member in archive if member.isfile()}


def nested(files):
    return unpack(next(data for name, data in files.items() if name.endswith(".tar.gz")))


class PortableExtensions(unittest.TestCase):
    def test_move_and_upgrade(self):
        root = Path(__file__).resolve().parents[1]
        package = root / "artifacts/x4-manager-install-r3-0.3.0-dev.tar.gz.b64"
        raw = package.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "17e1047df8b83d950552cdd71731fdd769a7bdd0e134f5aa90c40b8603475a16")
        files = unpack(base64.b64decode(raw))
        core = nested(nested(files))
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            for name in ("manager_cards.js", "manager_cards.py"):
                if name == "manager_cards.py":
                    self.assertEqual(files[name], (root / "scripts" / name).read_bytes())
                (workspace / name).write_bytes(files[name])
            installer = runpy.run_path(str(workspace / "manager_cards.py"))
            previous = workspace / "manager-cards.json"
            previous.write_bytes(files["kit.json"])
            (workspace / ".server-mode").write_text("offline")
            for number in range(2):
                app = workspace / str(number)
                for name, data in core.items():
                    if "/core/" in name:
                        path = app / name.split("/", 1)[1]
                        self.assertIn(app, path.resolve().parents)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data)
                installer["install_runtime"](app, json.loads(files["kit.json"]), previous)
                runtime = runpy.run_path(str(app / "core/manager_cards.py"))
                previous = app / "manager-cards.json"
                modules = app / "modules"
                source = modules / "system/system-linux"
                target = modules / "equipment/system-linux"
                if number == 0:
                    source.rename(target)
                    locale = target / "locales/ru.json"
                    labels = json.loads(locale.read_text())
                    labels["title"] = "Мой Linux"
                    locale.write_text(json.dumps(labels))
                state = runtime["sync"]()
                self.assertEqual(state["items"]["system-linux"]["module"], "equipment")
                self.assertEqual(state["items"]["system-linux"]["ru"], "Мой Linux")
                page = runtime["web_asset"](app / "core/web/index.html").decode()
                section = page.split('data-view="equipment"')[1].split("</section>")[0]
                self.assertIn('data-order-id="system-linux"', section)
                self.assertEqual(page.count('data-order-id="system-linux"'), 1)
                shutil.copytree(str(target), str(source))
                self.assertEqual(runtime["sync"]()["issues"], ["system-linux"])
                shutil.rmtree(str(source))


if __name__ == "__main__":
    unittest.main()
