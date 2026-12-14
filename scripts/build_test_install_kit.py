#!/usr/bin/env python3
"""Build a single-file PuTTY transfer kit for a gated core test install."""

from __future__ import annotations

import gzip
import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_SUFFIXES = {".py", ".json", ".service", ".html", ".css", ".js", ".md", ".conf"}
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from build_core_package import build as build_core_package  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "core"))
from core_package_validator import validate_package  # noqa: E402


def _add_file(archive: tarfile.TarFile, name: str, content: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(content)
    info.mode = mode
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mtime = 0
    archive.addfile(info, io.BytesIO(content))


def _kit_sources(package_path: Path, kit_root: str) -> list[tuple[str, bytes]]:
    sources: list[tuple[str, bytes]] = []
    core_root = REPO_ROOT / "core"
    for path in sorted(core_root.rglob("*")):
        if path.is_symlink():
            raise RuntimeError("symbolic links are not allowed in the transfer kit")
        if not path.is_file() or path.suffix not in ALLOWED_SUFFIXES:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        sources.append((kit_root + "/" + relative, path.read_bytes()))

    for suffix in ("", ".sha256"):
        path = package_path if not suffix else package_path.with_name(package_path.name + suffix)
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("validated payload or its SHA-256 sidecar is missing")
        sources.append((kit_root + "/payload/" + path.name, path.read_bytes()))

    package = validate_package(package_path)
    revision = package["source_revision"]
    if revision != "source-tree" and not COMMIT_PATTERN.fullmatch(revision):
        raise RuntimeError("core payload has an invalid source revision")
    payload_name = package_path.name
    instructions = (
        "X4 Manager installer " + (package.get("installer_version") or package["core_version"]) + "\n"
        "================================================\n\n"
        "This is a gated development test install. The target compatibility is not verified.\n"
        "It installs only the Manager core. It does not update Linux, install modules/extensions,\n"
        "change printer firmware, or edit printer configuration.\n\n"
        "For an installation contained in /home/mks/x4-manager, log in as mks and run:\n"
        "  mkdir -p /home/mks/x4-manager\n"
        "Copy this archive and its .sha256 sidecar to that folder, then run:\n"
        "  cd /home/mks/x4-manager\n"
        "  sha256sum -c " + kit_root + ".tar.gz.sha256\n"
        "  mkdir -- " + kit_root + "\n"
        "  tar -xzf " + kit_root + ".tar.gz --strip-components=1 -C " + kit_root + "\n"
        "  cd " + kit_root + "\n"
        "  python3 -B core/home_install.py install --autostart payload/" + payload_name + "\n\n"
        "Open http://PRINTER_IP:8088/ from a device on the same local network.\n"
        "Autostart registers the x4-manager-home.service unit through sudo; it runs as mks.\n"
        "For manual mode, omit --autostart and run python3 -B core/home_install.py start.\n\n"
        "For the separate system-service installation or to maintain an existing system install:\n"
        "  sudo python3 core/manager_installer_cli.py payload/" + payload_name + "\n\n"
        "Choose the installation and maintenance category for core and printer-software actions.\n"
        "The data and statistics category prints a one-time local JSON snapshot. It also works\n"
        "before Manager is installed, without sudo or a core payload, with this command:\n"
        "  python3 core/manager_installer_cli.py --collect-data all\n\n"
        "The payload SHA-256 sidecar is next to it in payload/. The installer verifies the payload\n"
        "and checks that its own source files match the payload before making changes. Use Up/Down\n"
        "and Enter to choose the printer model or action; Esc/Q cancels the menu. It asks you\n"
        "to confirm the physical printer model, Linux release and architecture for unverified install,\n"
        "recovery, or reinstall actions, and a separate final phrase before every write or removal. Recovery\n"
        "and full reinstall create and verify a backup first. Removal asks whether to keep a backup.\n\n"
        "The printer-software check and recovery are limited to X4 Pro/Plus on Debian base 10. Check\n"
        "downloads the matching 410–421 MB factory archive temporarily, compares selected Klipper,\n"
        "Moonraker, Fluidd, configuration, log, and G-code paths, then deletes the archive without\n"
        "changing printer files or services. Recovery downloads the archive after confirmation, backs\n"
        "up all of /home/mks, and overlays those paths; files absent from the archive are preserved.\n"
        "Neither operation restores Linux/eMMC or printer firmware.\n\n"
        "If the checks block the operation, stop and keep the printer unchanged. After a successful\n"
        "install, open http://<printer-ip>:8088/ from a device on the same LAN.\n"
    )
    sources.append((kit_root + "/INSTALL-PUTTY.txt", instructions.encode("utf-8")))
    checksum_lines = []
    for name, content in sorted(sources):
        relative = name[len(kit_root) + 1:]
        checksum_lines.append("{}  {}".format(hashlib.sha256(content).hexdigest(), relative))
    checksum_text = ("\n".join(checksum_lines) + "\n").encode("utf-8")
    sources.append((kit_root + "/SHA256SUMS", checksum_text))
    return sources


def build(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    package_path = build_core_package(output_dir)
    package = validate_package(package_path)
    version = package.get("installer_version") or package["core_version"]
    revision = package["source_revision"]
    kit_root = "x4-manager-test-install-kit-{}-{}".format(version, revision[:12])
    output_path = output_dir / (kit_root + ".tar.gz")
    sources = _kit_sources(package_path, kit_root)

    with output_path.open("wb") as raw_output:
        with gzip.GzipFile(fileobj=raw_output, mode="wb", filename="", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.GNU_FORMAT) as archive:
                for name, content in sorted(sources):
                    _add_file(archive, name, content)

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    output_path.with_name(output_path.name + ".sha256").write_text(
        "{}  {}\n".format(digest, output_path.name), encoding="utf-8"
    )
    return output_path


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "dist")
    args = parser.parse_args()
    try:
        output = build(args.output_dir.resolve())
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print("Created PuTTY test-install kit: {}".format(output))
    print("SHA-256 sidecar: {}.sha256".format(output.name))
    print("This development kit supports a gated core install, recovery, reinstall, and removal on recognized targets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
