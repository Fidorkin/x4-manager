#!/usr/bin/env python3
"""Restore the factory Klipper user-space tree without reflashing Linux/eMMC."""

from __future__ import annotations

import hashlib
import os
import pwd
import shutil
import stat
import subprocess
import tarfile
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Optional

from console_progress import DownloadProgress, report_step


HOME_ROOT = Path("/home/mks")
BACKUP_ROOT = Path("/var/backups/x4-printer-stack")
CACHE_ROOT = Path("/var/cache/x4-manager/printer-stack")
MAX_ARCHIVE_MEMBERS = 50000
MAX_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
FACTORY_ARCHIVES = {
    "x4-pro": {
        "name": "sw4pro-factory.tar.bz2",
        "size": 410448125,
        "sha256": "0cb73533060e1f810914f3af175776905d3ce72022c4149f5c8008a1d5eb1b94",
        "url": "https://github.com/Fidorkin/x4-manager/releases/download/factory-printer-software-2026-12-09/sw4pro-factory.tar.bz2",
    },
    "x4-plus": {
        "name": "sw4plus-factory.tar.bz2",
        "size": 421252109,
        "sha256": "47c770b66bd15b933d8863654f3d6b51e543b271c4e0fb9df2af8a5e998b8a67",
        "url": "https://github.com/Fidorkin/x4-manager/releases/download/factory-printer-software-2026-12-09/sw4plus-factory.tar.bz2",
    },
}
REQUIRED_TREE_NAMES = {"klipper", "moonraker", "fluidd", "klipper_config", "gcode_files"}
RESTORE_TREE_ALLOWLIST = {
    "klipper", "klippy-env", "klipper_config", "klipper_logs",
    "moonraker", "moonraker-env", "fluidd", "printer_data", "gcode_files",
}
SERVICE_ORDER = ("moonraker.service", "klipper.service")


class PrinterStackRecoveryError(RuntimeError):
    """The printer software recovery could not safely complete."""


def _require_root() -> None:
    if os.geteuid() != 0:
        raise PrinterStackRecoveryError("Run the recovery mode as root.")


def _ensure_root_directory(path: Path) -> None:
    if not path.is_absolute():
        raise PrinterStackRecoveryError("A recovery directory must be absolute.")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            try:
                current.mkdir(mode=0o700)
                os.chown(str(current), 0, 0)
                os.chmod(str(current), 0o700)
                info = current.lstat()
            except OSError as error:
                raise PrinterStackRecoveryError("Could not create a protected recovery directory.") from error
        except OSError as error:
            raise PrinterStackRecoveryError("Could not inspect a recovery directory.") from error
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or info.st_uid != 0 or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
            raise PrinterStackRecoveryError("A recovery path is not a protected root-owned directory: {}".format(current))


def _unlink_if_present(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _home_preflight() -> tuple[int, int]:
    try:
        info = HOME_ROOT.lstat()
    except OSError as error:
        raise PrinterStackRecoveryError("The printer home directory /home/mks is unavailable.") from error
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise PrinterStackRecoveryError("/home/mks is not a regular directory; recovery stopped.")
    try:
        account = pwd.getpwnam("mks")
    except KeyError as error:
        raise PrinterStackRecoveryError("The mks account could not be verified.") from error
    if info.st_uid != account.pw_uid:
        raise PrinterStackRecoveryError("/home/mks is not owned by the mks account; recovery stopped.")
    nested_mounts = _nested_mounts(HOME_ROOT)
    if nested_mounts:
        raise PrinterStackRecoveryError(
            "Unmount removable or nested filesystems inside /home/mks before recovery: {}".format(
                ", ".join(str(path) for path in nested_mounts[:8])
            )
        )
    return account.pw_uid, account.pw_gid


def _unescape_mount_path(value: str) -> str:
    return (value.replace("\\040", " ").replace("\\011", "\t")
            .replace("\\012", "\n").replace("\\134", "\\"))


def _nested_mounts(root: Path) -> list[Path]:
    found = []
    try:
        lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise PrinterStackRecoveryError("Mounted filesystems could not be checked.") from error
    root_text = str(root)
    for line in lines:
        fields = line.split()
        if len(fields) < 5:
            raise PrinterStackRecoveryError("The mount table is malformed; recovery stopped.")
        mountpoint = Path(_unescape_mount_path(fields[4]))
        if mountpoint != root and str(mountpoint).startswith(root_text + "/"):
            found.append(mountpoint)
    return sorted(set(found))


def _archive_member_path(name: str) -> str:
    if not isinstance(name, str) or "\\" in name or "\x00" in name or name.startswith("/"):
        raise PrinterStackRecoveryError("The factory archive contains an unsafe path.")
    while name.startswith("./"):
        name = name[2:]
    if name in {"", "."}:
        return ""
    # Tar writers commonly add one trailing slash to directory headers.
    # Normalize that portable spelling before validating components. Avoid
    # relying on PurePosixPath's normalization here: this code must behave the
    # same on Debian 10's Python 3.7 and newer development interpreters.
    if name.endswith("/") and not name.endswith("//"):
        name = name[:-1]
    parts = name.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise PrinterStackRecoveryError("The factory archive contains a traversing path.")
    return "/".join(parts)


def _validate_archive(path: Path) -> dict[str, Any]:
    total = 0
    count = 0
    names = set()
    raw_roots = set()
    try:
        with tarfile.open(str(path), mode="r:bz2") as archive:
            for member in archive:
                count += 1
                if count > MAX_ARCHIVE_MEMBERS:
                    raise PrinterStackRecoveryError("The factory archive has too many entries.")
                name = _archive_member_path(member.name)
                if not name:
                    continue
                if name in names:
                    raise PrinterStackRecoveryError("The factory archive contains duplicate paths.")
                names.add(name)
                top_name = name.split("/", 1)[0]
                raw_roots.add(("./" if member.name.startswith("./") else "") + top_name)
                if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                    raise PrinterStackRecoveryError("The factory archive contains a special file.")
                if member.mode & 0o7000:
                    raise PrinterStackRecoveryError("The factory archive contains a privileged file mode.")
                if member.size < 0:
                    raise PrinterStackRecoveryError("The factory archive contains an invalid file size.")
                total += member.size
                if total > MAX_UNPACKED_BYTES:
                    raise PrinterStackRecoveryError("The factory archive expands beyond the safety limit.")
                if member.issym() or member.islnk():
                    target = member.linkname
                    if not isinstance(target, str) or "\x00" in target:
                        raise PrinterStackRecoveryError("The factory archive contains an invalid link.")
                    if member.islnk():
                        _archive_member_path(target)
                    elif target.startswith("/"):
                        # The pinned vendor-derived factory tree includes system interpreter links.
                        # Their targets are trusted only after the fixed upstream SHA-256 matches.
                        pass
            top_level = {name.split("/", 1)[0] for name in names}
            missing = REQUIRED_TREE_NAMES - top_level
            if missing:
                raise PrinterStackRecoveryError(
                    "The factory archive is missing expected printer files: {}".format(", ".join(sorted(missing)))
                )
    except (OSError, EOFError, tarfile.TarError) as error:
        raise PrinterStackRecoveryError("The factory archive could not be read completely.") from error
    roots = sorted(root for root in raw_roots if _archive_member_path(root) in RESTORE_TREE_ALLOWLIST)
    return {"members": count, "unpacked_bytes": total, "restore_roots": roots}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            while True:
                block = source.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
    except OSError as error:
        raise PrinterStackRecoveryError("A recovery file could not be read.") from error
    return digest.hexdigest()


def _download_factory_archive(model: str) -> tuple[Path, dict[str, Any]]:
    metadata = FACTORY_ARCHIVES[model]
    _ensure_root_directory(CACHE_ROOT)
    destination = CACHE_ROOT / metadata["name"]
    if destination.exists() or destination.is_symlink():
        info = destination.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise PrinterStackRecoveryError("The cached factory archive is not a regular file.")
        if info.st_size == metadata["size"] and _sha256(destination) == metadata["sha256"]:
            print("Заводской архив уже скачан и проверен по SHA-256.")
            return destination, metadata
        destination.unlink()
    free = shutil.disk_usage(str(CACHE_ROOT)).free
    if free < metadata["size"] + 64 * 1024 * 1024:
        raise PrinterStackRecoveryError("There is not enough free space to download and verify the factory archive.")
    partial = CACHE_ROOT / (metadata["name"] + ".part-" + uuid.uuid4().hex)
    progress = DownloadProgress("Скачивание заводского архива", metadata["size"])
    try:
        request = urllib.request.Request(metadata["url"], headers={"User-Agent": "X4-Manager-Recovery/0.1"})
        with urllib.request.urlopen(request, timeout=30) as response:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme != "https" or final.hostname not in {"github.com", "release-assets.githubusercontent.com"}:
                raise PrinterStackRecoveryError("The factory archive download left the approved HTTPS host.")
            length = response.headers.get("Content-Length")
            if length and int(length) != metadata["size"]:
                raise PrinterStackRecoveryError("The factory archive size differs from the pinned release record.")
            digest = hashlib.sha256()
            count = 0
            descriptor = os.open(str(partial), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                with os.fdopen(descriptor, "wb", closefd=True) as output:
                    while True:
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        count += len(block)
                        if count > metadata["size"]:
                            raise PrinterStackRecoveryError("The factory archive is larger than expected.")
                        digest.update(block)
                        output.write(block)
                        progress.update(count)
                    output.flush()
                    os.fsync(output.fileno())
            except Exception:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
                raise
        if count != metadata["size"] or digest.hexdigest() != metadata["sha256"]:
            raise PrinterStackRecoveryError("The factory archive did not match its pinned size and SHA-256.")
        os.chown(str(partial), 0, 0)
        os.chmod(str(partial), 0o600)
        os.rename(str(partial), str(destination))
        progress.finish("Архив загружен; размер и SHA-256 совпали.")
    except PrinterStackRecoveryError:
        progress.finish("Загрузка остановлена; временный файл удалён.")
        _unlink_if_present(partial)
        raise
    except Exception as error:
        progress.finish("Загрузка не завершена; временный файл удалён.")
        _unlink_if_present(partial)
        raise PrinterStackRecoveryError("The factory archive download failed; the printer was not changed.") from error
    return destination, metadata


def _tree_size(path: Path) -> int:
    total = 0
    for current_root, dirnames, filenames in os.walk(str(path), followlinks=False):
        current = Path(current_root)
        for name in dirnames + filenames:
            item = current / name
            try:
                info = item.lstat()
            except OSError as error:
                raise PrinterStackRecoveryError("The printer home changed during backup.") from error
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def _preflight_backup_capacity() -> int:
    _ensure_root_directory(BACKUP_ROOT)
    estimated = _tree_size(HOME_ROOT)
    margin = max(64 * 1024 * 1024, estimated // 100)
    if shutil.disk_usage(str(BACKUP_ROOT)).free < estimated + margin:
        raise PrinterStackRecoveryError(
            "Not enough backup space for /home/mks. Add free storage or reduce files, then retry."
        )
    return estimated


def _verify_backup(path: Path) -> dict[str, Any]:
    count = 0
    try:
        with tarfile.open(str(path), mode="r:gz") as archive:
            for member in archive:
                count += 1
                name = _archive_member_path(member.name)
                if name != "home/mks" and not name.startswith("home/mks/"):
                    raise PrinterStackRecoveryError("The backup contains a path outside /home/mks.")
                if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                    raise PrinterStackRecoveryError("The backup contains a special file.")
                if member.isfile():
                    handle = archive.extractfile(member)
                    if handle is None:
                        raise PrinterStackRecoveryError("A backup file could not be read.")
                    while handle.read(1024 * 1024):
                        pass
    except (OSError, EOFError, tarfile.TarError) as error:
        raise PrinterStackRecoveryError("The printer files backup could not be verified.") from error
    if count == 0:
        raise PrinterStackRecoveryError("The printer files backup is empty.")
    return {"members": count, "sha256": _sha256(path)}


def _create_home_backup() -> dict[str, Any]:
    _preflight_backup_capacity()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    final = BACKUP_ROOT / ("x4-printer-files-{}-{}.tar.gz".format(stamp, uuid.uuid4().hex[:8]))
    partial = final.with_suffix(final.suffix + ".partial")
    try:
        with tarfile.open(str(partial), mode="w:gz", compresslevel=6) as archive:
            archive.add(str(HOME_ROOT), arcname="home/mks", recursive=True)
        verification = _verify_backup(partial)
        os.chown(str(partial), 0, 0)
        os.chmod(str(partial), 0o600)
        os.rename(str(partial), str(final))
        sidecar = final.with_name(final.name + ".sha256")
        sidecar.write_text("{}  {}\n".format(verification["sha256"], final.name), encoding="ascii")
        os.chown(str(sidecar), 0, 0)
        os.chmod(str(sidecar), 0o600)
    except Exception as error:
        _unlink_if_present(partial)
        if isinstance(error, PrinterStackRecoveryError):
            raise
        raise PrinterStackRecoveryError("Could not create and verify the printer files backup.") from error
    return {"path": str(final), "sha256": verification["sha256"], "members": verification["members"]}


def _unit_state(unit: str) -> tuple[str, str]:
    result = subprocess.run(
        ["/bin/systemctl", "show", "--property=LoadState", "--property=ActiveState", "--value", unit],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=20, check=False, close_fds=True,
    )
    if result.returncode != 0 and b"could not be found" in result.stderr.lower():
        return "not-found", "inactive"
    if result.returncode != 0:
        raise PrinterStackRecoveryError("Could not determine systemd state for {}.".format(unit))
    lines = result.stdout.decode("utf-8", "replace").splitlines()
    if len(lines) != 2 or not all(lines):
        raise PrinterStackRecoveryError("The systemd response for {} is ambiguous.".format(unit))
    return lines[0], lines[1]


def _change_service(action: str, unit: str) -> None:
    result = subprocess.run(
        ["/bin/systemctl", action, unit], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=False, close_fds=True,
    )
    if result.returncode != 0:
        raise PrinterStackRecoveryError("systemctl {} failed for {}.".format(action, unit))


def _extract(archive_path: Path, destination: Path, roots: list[str]) -> None:
    if not roots or any(_archive_member_path(root) not in RESTORE_TREE_ALLOWLIST for root in roots):
        raise PrinterStackRecoveryError("The factory archive has no safe Klipper/Fluidd file roots.")
    result = subprocess.run(
        ["/bin/tar", "--extract", "--file", str(archive_path), "--directory", str(destination),
         "--overwrite", "--same-owner", "--numeric-owner", "--"] + roots,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=1800, check=False, close_fds=True,
    )
    if result.returncode != 0:
        raise PrinterStackRecoveryError("The verified factory files could not be extracted completely.")


def _restore_backup(path: Path) -> None:
    result = subprocess.run(
        ["/bin/tar", "--extract", "--file", str(path), "--directory", "/",
         "--overwrite", "--same-owner", "--numeric-owner"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=1800, check=False, close_fds=True,
    )
    if result.returncode != 0:
        raise PrinterStackRecoveryError("Automatic rollback failed; keep the verified backup at {}.".format(path))


def inspect_factory_archive(model: str) -> dict[str, Any]:
    """Return the pinned recovery archive record without downloading or writing."""
    if model not in FACTORY_ARCHIVES:
        return {"state": "unsupported_model", "model": model}
    return {"state": "available", "model": model, **FACTORY_ARCHIVES[model]}


def _file_digest(handle: Any) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while True:
        block = handle.read(1024 * 1024)
        if not block:
            break
        size += len(block)
        digest.update(block)
    return digest.hexdigest(), size


def _factory_manifest(path: Path, restore_roots: list[str]) -> dict[str, dict[str, Any]]:
    roots = {_archive_member_path(root) for root in restore_roots}
    manifest = {}
    try:
        with tarfile.open(str(path), mode="r:bz2") as archive:
            for member in archive:
                name = _archive_member_path(member.name)
                if not name or not any(name == root or name.startswith(root + "/") for root in roots):
                    continue
                if member.isdir():
                    kind = "directory"
                elif member.isfile() or member.islnk():
                    kind = "file"
                elif member.issym():
                    kind = "symlink"
                else:
                    raise PrinterStackRecoveryError("The factory archive contains an unsupported file type.")
                entry = {
                    "kind": kind,
                    "mode": member.mode & 0o7777,
                    "uid": member.uid,
                    "gid": member.gid,
                }
                if kind == "file":
                    source = archive.extractfile(member)
                    if source is None:
                        raise PrinterStackRecoveryError("A factory file could not be read for comparison.")
                    entry["sha256"], entry["size"] = _file_digest(source)
                elif kind == "symlink":
                    entry["link_target"] = member.linkname
                manifest[name] = entry
    except (OSError, EOFError, tarfile.TarError) as error:
        raise PrinterStackRecoveryError("The factory file list could not be read for comparison.") from error
    if not manifest:
        raise PrinterStackRecoveryError("No factory Klipper/Fluidd paths were available for comparison.")
    return manifest


def _live_manifest(roots: list[str]) -> dict[str, dict[str, Any]]:
    manifest = {}
    for root_name in roots:
        root = HOME_ROOT / _archive_member_path(root_name)
        try:
            root_info = root.lstat()
        except FileNotFoundError:
            continue
        except OSError as error:
            raise PrinterStackRecoveryError("A printer path could not be inspected.") from error
        root_relative = root.relative_to(HOME_ROOT).as_posix()
        root_kind = "directory" if stat.S_ISDIR(root_info.st_mode) else (
            "symlink" if stat.S_ISLNK(root_info.st_mode) else "special"
        )
        root_entry = {
            "kind": root_kind,
            "mode": stat.S_IMODE(root_info.st_mode),
            "uid": root_info.st_uid,
            "gid": root_info.st_gid,
        }
        if root_kind == "symlink":
            root_entry["link_target"] = os.readlink(str(root))
        manifest[root_relative] = root_entry
        if root_kind != "directory":
            continue
        for current_root, dirnames, filenames in os.walk(str(root), followlinks=False):
            current = Path(current_root)
            names = list(dirnames) + list(filenames)
            for name in names:
                item = current / name
                relative = item.relative_to(HOME_ROOT).as_posix()
                try:
                    info = item.lstat()
                except OSError as error:
                    raise PrinterStackRecoveryError("A printer path changed during comparison.") from error
                if stat.S_ISDIR(info.st_mode):
                    kind = "directory"
                elif stat.S_ISREG(info.st_mode):
                    kind = "file"
                elif stat.S_ISLNK(info.st_mode):
                    kind = "symlink"
                else:
                    kind = "special"
                entry = {
                    "kind": kind,
                    "mode": stat.S_IMODE(info.st_mode),
                    "uid": info.st_uid,
                    "gid": info.st_gid,
                }
                if kind == "file":
                    try:
                        descriptor = os.open(
                            str(item), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
                        )
                        with os.fdopen(descriptor, "rb") as source:
                            opened = os.fstat(source.fileno())
                            if not stat.S_ISREG(opened.st_mode):
                                raise PrinterStackRecoveryError("A printer file changed type during comparison.")
                            entry["sha256"], entry["size"] = _file_digest(source)
                    except (OSError, IOError) as error:
                        raise PrinterStackRecoveryError("A printer file could not be read for comparison.") from error
                elif kind == "symlink":
                    entry["link_target"] = os.readlink(str(item))
                manifest[relative] = entry
            # Do not recurse into symlinked directories, but keep their links in the manifest.
            dirnames[:] = [name for name in dirnames if not (current / name).is_symlink()]
    return manifest


def _report_differences(factory: dict[str, dict[str, Any]],
                        local: dict[str, dict[str, Any]]) -> dict[str, Any]:
    missing = sorted(set(factory) - set(local))
    extra = sorted(set(local) - set(factory))
    changed = []
    for name in sorted(set(factory) & set(local)):
        expected = factory[name]
        observed = local[name]
        fields = [key for key in ("kind", "size", "sha256", "link_target", "mode", "uid", "gid")
                  if expected.get(key) != observed.get(key)]
        if fields:
            changed.append({"path": name, "differences": fields})

    def sample(items: list[Any]) -> dict[str, Any]:
        return {"count": len(items), "items": items[:100], "truncated": len(items) > 100}

    return {
        "state": "factory_match" if not (missing or extra or changed) else "differences_found",
        "factory_entries": len(factory),
        "local_entries": len(local),
        "missing_from_printer": sample(missing),
        "extra_on_printer": sample(extra),
        "different_from_factory": sample(changed),
    }


def check_printer_stack(model: str) -> dict[str, Any]:
    """Compare selected printer-software trees with the pinned factory archive; never restore files."""
    _require_root()
    if model not in FACTORY_ARCHIVES:
        raise PrinterStackRecoveryError("No pinned factory archive matches the confirmed printer model.")
    from compatibility import debian_base_release
    from host_report import read_os_release

    linux = debian_base_release(read_os_release())
    if linux.get("family") != "debian" or str(linux.get("base_release")) != "10":
        raise PrinterStackRecoveryError(
            "Factory comparison is limited to Debian base release 10; the printer was not changed."
        )
    _home_preflight()
    archive_path, metadata = _download_factory_archive(model)
    try:
        report_step("start", "Проверяю состав и пути заводского архива")
        archive_report = _validate_archive(archive_path)
        report_step("done", "Архив прошёл проверку структуры")
        report_step("start", "Сверяю файлы заводского архива с файлами принтера")
        factory = _factory_manifest(archive_path, archive_report["restore_roots"])
        local = _live_manifest(sorted(RESTORE_TREE_ALLOWLIST))
        differences = _report_differences(factory, local)
        report_step("done", "Сравнение файлов завершено")
        service_states = {}
        for unit in ("klipper.service", "moonraker.service"):
            load_state, active_state = _unit_state(unit)
            service_states[unit] = {"load_state": load_state, "active_state": active_state}
        files_match = differences["state"] == "factory_match"
        services_ok = all(
            state.get("load_state") == "loaded" and state.get("active_state") == "active"
            for state in service_states.values()
        )
        if files_match and not services_ok:
            differences["state"] = "files_match_services_not_active"
        return {
            **differences,
            "mode": "printer_stack_check",
            "model": model,
            "factory_archive": metadata["name"],
            "factory_archive_sha256": metadata["sha256"],
            "service_states": service_states,
            "restored_roots": archive_report["restore_roots"],
            "factory_files_match": files_match,
            "services_ok": services_ok,
            "factory_match": files_match and services_ok,
            "files_changed": False,
        }
    finally:
        # Comparison uses the archive only temporarily; rerun downloads it again.
        _unlink_if_present(archive_path)


def recover_printer_stack(model: str) -> dict[str, Any]:
    """Back up /home/mks, overlay only the pinned Klipper/Fluidd roots, then restart services."""
    _require_root()
    if model not in FACTORY_ARCHIVES:
        raise PrinterStackRecoveryError("No pinned factory archive matches the confirmed printer model.")
    # Repeat the installer gate in the writer itself so direct calls cannot
    # bypass the Debian 10 factory-image restriction.
    from compatibility import debian_base_release
    from host_report import read_os_release

    linux = debian_base_release(read_os_release())
    if linux.get("family") != "debian" or str(linux.get("base_release")) != "10":
        raise PrinterStackRecoveryError(
            "Factory printer-software recovery is limited to Debian base release 10; this system was not changed."
        )
    _home_preflight()
    # Check backup capacity before the 400+ MB download and before stopping services.
    _preflight_backup_capacity()
    archive_path, metadata = _download_factory_archive(model)
    try:
        report_step("start", "Проверяю состав и пути заводского архива")
        archive_report = _validate_archive(archive_path)
        report_step("done", "Архив прошёл проверку структуры")
        states = {}
        for unit in SERVICE_ORDER:
            load_state, active_state = _unit_state(unit)
            if unit in {"klipper.service", "moonraker.service"} and load_state != "loaded":
                raise PrinterStackRecoveryError("Required printer service {} is not loaded.".format(unit))
            states[unit] = {"load_state": load_state, "active_state": active_state}
        _preflight_backup_capacity()
    except Exception as error:
        _unlink_if_present(archive_path)
        raise PrinterStackRecoveryError(
            "Recovery preflight failed before any printer changes; no backup was created: {}".format(error)
        ) from error
    stopped = []
    backup: Optional[dict[str, Any]] = None
    try:
        for unit in SERVICE_ORDER:
            if states[unit]["load_state"] == "loaded" and states[unit]["active_state"] == "active":
                report_step("start", "Останавливаю {}".format(unit))
                _change_service("stop", unit)
                stopped.append(unit)
                report_step("done", "Остановлена {}".format(unit))
        report_step("start", "Создаю и проверяю резервную копию /home/mks")
        backup = _create_home_backup()
        report_step("done", "Резервная копия /home/mks проверена")
        report_step("start", "Восстанавливаю выбранные каталоги принтерной системы")
        _extract(archive_path, HOME_ROOT, archive_report["restore_roots"])
        report_step("done", "Файлы заводской системы восстановлены")
        try:
            account = pwd.getpwnam("mks")
        except KeyError as error:
            raise PrinterStackRecoveryError("The mks account disappeared during recovery.") from error
        os.chown(str(HOME_ROOT), account.pw_uid, account.pw_gid)
        report_step("start", "Перезапускаю Klipper и Moonraker")
        for unit in ("klipper.service", "moonraker.service"):
            _change_service("restart", unit)
        report_step("done", "Klipper и Moonraker перезапущены")
    except Exception as error:
        try:
            if backup is not None:
                for unit in SERVICE_ORDER:
                    load_state, active_state = _unit_state(unit)
                    if load_state == "loaded" and active_state == "active":
                        _change_service("stop", unit)
                _restore_backup(Path(backup["path"]))
                for unit in ("klipper.service", "moonraker.service"):
                    _change_service("restart", unit)
            else:
                for unit in stopped:
                    _change_service("start", unit)
        except Exception as rollback_error:
            raise PrinterStackRecoveryError(
                "Recovery failed and automatic rollback needs manual review. Verified backup: {}. {}".format(
                    backup["path"] if backup else "not created", rollback_error
                )
            ) from error
        if backup is not None:
            if isinstance(error, PrinterStackRecoveryError):
                raise PrinterStackRecoveryError(
                    "{} Verified backup retained at {}.".format(error, backup["path"])
                ) from error
            raise PrinterStackRecoveryError(
                "Recovery failed; the verified backup was restored and retained at {}.".format(backup["path"])
            ) from error
        if isinstance(error, PrinterStackRecoveryError):
            raise PrinterStackRecoveryError(
                "{} No backup was created; original service states were restored.".format(error)
            ) from error
        raise PrinterStackRecoveryError(
            "Recovery failed before creating a backup; original service states were restored."
        ) from error
    finally:
        # The pinned 410–421 MB archive is fetched again if a later retry is needed.
        _unlink_if_present(archive_path)
    return {
        "state": "printer_stack_recovered",
        "mode": "printer_stack_recovery",
        "model": model,
        "factory_archive": metadata["name"],
        "factory_archive_sha256": metadata["sha256"],
        "archive_members": archive_report["members"],
        "backup": backup,
        "restored_roots": archive_report["restore_roots"],
        "files_not_in_factory_archive": "preserved_by_overlay",
        "services_restarted": ["klipper.service", "moonraker.service"],
        "linux_or_emmc_reflashed": False,
    }
