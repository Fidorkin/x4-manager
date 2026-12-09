#!/usr/bin/env python3
"""Build an offline X4 Manager core payload for a gated test installer only."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Iterable


REPO_ROOT = Path(__file__).resolve().parents[1]
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
ALLOWED_CORE_SUFFIXES = {".py", ".json", ".service", ".html", ".css", ".js", ".conf"}
DOCUMENT_FILES = (
    Path("README.md"),
    Path("core/README.md"),
    Path("docs/architecture/manager-core-and-installer.md"),
)

sys.path.insert(0, str(REPO_ROOT / "core"))
from adapter_registry import load_registry  # noqa: E402


def git_revision() -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
        status = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "status", "--porcelain", "--untracked-files=all"],
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
        if status.stdout.strip():
            raise RuntimeError("refusing to build a core package from a dirty working tree")
        revision = result.stdout.strip()
        return revision if COMMIT_PATTERN.fullmatch(revision) else "source-tree"
    except RuntimeError:
        raise
    except (OSError, subprocess.SubprocessError):
        return "source-tree"


def collect_sources() -> list[tuple[Path, bytes]]:
    sources: list[tuple[Path, bytes]] = []
    core_root = REPO_ROOT / "core"
    for path in sorted(core_root.rglob("*")):
        if path.is_symlink():
            raise RuntimeError("symbolic links are not allowed inside the core package")
        if not path.is_file() or path.suffix not in ALLOWED_CORE_SUFFIXES:
            continue
        relative = path.relative_to(REPO_ROOT)
        sources.append((relative, path.read_bytes()))

    for relative in DOCUMENT_FILES:
        path = REPO_ROOT / relative
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("required package document is missing or unsafe: {}".format(relative))
        sources.append((relative, path.read_bytes()))
    if len({path for path, _content in sources}) != len(sources):
        raise RuntimeError("core package source paths are duplicated")
    return sources


def checksum_file(sources: Iterable[tuple[Path, bytes]]) -> bytes:
    lines = [
        "{}  {}".format(hashlib.sha256(content).hexdigest(), relative.as_posix())
        for relative, content in sorted(sources, key=lambda entry: entry[0].as_posix())
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def add_bytes(archive: tarfile.TarFile, name: str, content: bytes,
              mode: int = 0o644) -> None:
    import io

    info = tarfile.TarInfo(name)
    info.size = len(content)
    info.mode = mode
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mtime = 0
    archive.addfile(info, io.BytesIO(content))


def build(output_dir: Path) -> Path:
    registry = load_registry()
    if registry.get("state") != "validated":
        raise RuntimeError("bundled adapter catalog is invalid; refusing to build")
    build_info = json.loads((REPO_ROOT / "core/build_info.json").read_text(encoding="utf-8"))
    if build_info.get("bundle_format") != 1:
        raise RuntimeError("unsupported core package format")

    revision = git_revision()
    sources = collect_sources()
    packaged_sources = []
    for relative, content in sources:
        if relative == Path("core/build_info.json"):
            metadata = json.loads(content.decode("utf-8"))
            metadata["source_commit"] = revision if COMMIT_PATTERN.fullmatch(revision) else None
            content = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        packaged_sources.append((relative, content))
    sources = packaged_sources

    version = str(build_info["core_version"])
    package_name = "x4-manager-core-{}-{}".format(version, revision[:12])
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / (package_name + ".tar.gz")
    package_info = {
        "bundle_format": 1,
        "bundle_type": "offline_core_payload",
        "core_version": version,
        "source_revision": revision,
        "minimum_python": build_info["minimum_python"],
        "minimum_systemd_version": build_info["minimum_systemd_version"],
        "offline_adapters_included": True,
        "contains_linux_or_emmc_images": False,
        "installation_supported": False,
        "included_source_files": [path.as_posix() for path, _content in sources],
    }

    with output_path.open("wb") as raw_output:
        with gzip.GzipFile(fileobj=raw_output, mode="wb", filename="", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.GNU_FORMAT) as archive:
                for relative, content in sorted(sources, key=lambda entry: entry[0].as_posix()):
                    add_bytes(archive, package_name + "/" + relative.as_posix(), content)
                add_bytes(
                    archive,
                    package_name + "/CORE-PACKAGE-INFO.json",
                    (json.dumps(package_info, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                )
                add_bytes(archive, package_name + "/SHA256SUMS", checksum_file(sources))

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
        output_path = build(args.output_dir.resolve())
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    print("Created offline core payload: {}".format(output_path))
    print("SHA-256: {} ({}.sha256)".format(digest, output_path.name))
    print("This is not a generally supported installer; only test_install_cli.py offers a gated")
    print("development test install for a planned, unverified printer/Linux target.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
