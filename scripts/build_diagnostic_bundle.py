#!/usr/bin/env python3
"""Build an offline, read-only X4 Manager diagnostic bundle."""

from __future__ import annotations

import argparse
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
CORE_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
sys.path.insert(0, str(REPO_ROOT / "core"))

from adapter_registry import load_registry  # noqa: E402


DOCUMENT_FILES = (
    Path("README.md"),
    Path("core/README.md"),
    Path("docs/architecture/manager-core-and-installer.md"),
)
DIAGNOSTIC_CORE_FILES = {
    Path("core/api_server.py"),
    Path("core/adapter_registry.py"),
    Path("core/adapter_runtime.py"),
    Path("core/build_info.json"),
    Path("core/bundle_validator.py"),
    Path("core/compatibility.py"),
    Path("core/compatibility_matrix.json"),
    Path("core/host_report.py"),
    Path("core/installer_decision.py"),
    Path("core/installer_plan.py"),
    Path("core/nginx_preflight.py"),
    Path("core/ownership_manifest.py"),
    Path("core/service_unit.py"),
    Path("core/systemd/x4-manager.service"),
}
DIAGNOSTIC_WEB_FILES = {
    Path("core/web/index.html"),
    Path("core/web/app.css"),
    Path("core/web/app.js"),
}
DIAGNOSTIC_NGINX_FILES = {Path("core/nginx/x4-manager.conf")}


def git_revision() -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "source-tree"


def collect_sources() -> list[tuple[Path, bytes]]:
    sources: list[tuple[Path, bytes]] = []
    core_root = REPO_ROOT / "core"
    core_entries = list(core_root.rglob("*"))
    if any(path.is_symlink() for path in core_entries):
        raise RuntimeError("symbolic links are not allowed inside the core bundle")
    core_paths = []
    for path in core_entries:
        relative_path = path.relative_to(REPO_ROOT)
        if (path.is_file()
                and (path.suffix in {".py", ".json", ".service"}
                     or relative_path in DIAGNOSTIC_WEB_FILES
                     or relative_path in DIAGNOSTIC_NGINX_FILES)
                and (relative_path in DIAGNOSTIC_CORE_FILES
                     or relative_path in DIAGNOSTIC_WEB_FILES
                     or relative_path in DIAGNOSTIC_NGINX_FILES
                     or relative_path.parts[:2] == ("core", "adapters"))):
            core_paths.append(relative_path)
    for relative_path in (*DOCUMENT_FILES, *core_paths):
        path = REPO_ROOT / relative_path
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"required package file is missing or unsafe: {relative_path}")
        sources.append((relative_path, path.read_bytes()))
    return sources


def checksum_file(sources: Iterable[tuple[Path, bytes]]) -> bytes:
    lines = []
    for relative_path, content in sorted(sources, key=lambda entry: entry[0].as_posix()):
        lines.append(f"{hashlib.sha256(content).hexdigest()}  {relative_path.as_posix()}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def add_bytes(archive: tarfile.TarFile, archive_path: str, content: bytes,
              mode: int = 0o644) -> None:
    import io

    info = tarfile.TarInfo(archive_path)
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
        raise RuntimeError("unsupported diagnostic bundle format")

    sources = collect_sources()
    revision = git_revision()
    packaged_sources = []
    for relative_path, content in sources:
        if relative_path == Path("core/build_info.json"):
            build_info_content = json.loads(content.decode("utf-8"))
            build_info_content["source_commit"] = (
                revision if CORE_COMMIT_PATTERN.fullmatch(revision) else None
            )
            content = (json.dumps(build_info_content, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        packaged_sources.append((relative_path, content))
    sources = packaged_sources
    version = str(build_info["core_version"])
    package_name = f"x4-manager-diagnostic-{version}-{revision[:12]}"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{package_name}.tar.gz"

    metadata = {
        "bundle_format": 1,
        "bundle_type": "read_only_diagnostics",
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
                for relative_path, content in sorted(sources, key=lambda entry: entry[0].as_posix()):
                    add_bytes(archive, f"{package_name}/{relative_path.as_posix()}", content)
                add_bytes(
                    archive,
                    f"{package_name}/BUNDLE-INFO.json",
                    (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                )
                add_bytes(
                    archive,
                    f"{package_name}/SHA256SUMS",
                    checksum_file(sources),
                )
    archive_digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    output_path.with_name(output_path.name + ".sha256").write_text(
        f"{archive_digest}  {output_path.name}\n",
        encoding="utf-8",
    )
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "dist",
        help="directory for the compressed diagnostic archive",
    )
    args = parser.parse_args()
    try:
        output_path = build(args.output_dir.resolve())
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    print(f"Created read-only diagnostic bundle: {output_path}")
    print(f"SHA-256: {digest} ({output_path.name}.sha256)")
    print("This bundle cannot install, update, recover, or remove X4 Manager.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
