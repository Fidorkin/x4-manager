#!/usr/bin/env python3
"""Serve the minimal local X4 Manager system API using Python's standard library."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import platform
import re
import stat
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlsplit

from host_report import collect_report, read_os_release, read_text


BUILD_INFO_PATH = Path(__file__).with_name("build_info.json")
DEVICE_TREE_MODEL_PATH = Path("/proc/device-tree/model")
WEB_ROOT = Path(__file__).with_name("web")
DEFAULT_PORT = 8081
LOOPBACK = "127.0.0.1"
LAN_NETWORKS = tuple(ipaddress.IPv4Network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
))
CORE_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
STATIC_ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8", 128 * 1024),
    "/app.css": ("app.css", "text/css; charset=utf-8", 128 * 1024),
    "/app.js": ("app.js", "text/javascript; charset=utf-8", 256 * 1024),
}


def read_root_filesystem() -> Optional[Dict[str, Any]]:
    """Read capacity figures for / without claiming the backing device is eMMC."""
    try:
        stats = os.statvfs("/")
        fragment_size = int(stats.f_frsize or stats.f_bsize)
        total_bytes = int(stats.f_blocks) * fragment_size
        free_bytes = int(stats.f_bfree) * fragment_size
        available_bytes = int(stats.f_bavail) * fragment_size
    except (AttributeError, OSError, TypeError, ValueError):
        return None
    if fragment_size <= 0 or total_bytes <= 0:
        return None
    used_bytes = total_bytes - free_bytes
    if used_bytes < 0 or available_bytes < 0:
        return None
    return {
        "mountpoint": "/",
        "total_bytes": total_bytes,
        "used_bytes": used_bytes,
        "available_bytes": min(available_bytes, total_bytes),
        "backing_device_confirmed": False,
    }


def load_system_payload() -> Dict[str, Any]:
    """Return core versions and read-only Linux observations for the local API."""
    try:
        build_info = json.loads(BUILD_INFO_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("Core build metadata is unavailable or invalid.") from error
    if not isinstance(build_info, dict):
        raise RuntimeError("Core build metadata must contain a JSON object.")
    version = build_info.get("core_version")
    api_version = build_info.get("api_version")
    source_commit = build_info.get("source_commit")
    if not isinstance(version, str) or not version:
        raise RuntimeError("Core version is missing from build metadata.")
    if not isinstance(api_version, str) or not api_version:
        raise RuntimeError("API version is missing from build metadata.")
    if source_commit is not None and (
            not isinstance(source_commit, str)
            or not CORE_COMMIT_PATTERN.fullmatch(source_commit)):
        raise RuntimeError("Core source commit is invalid in build metadata.")
    os_release = read_os_release()
    return {
        "manager_id": "x4-manager",
        "version": version,
        "api_version": api_version,
        "installer_version": build_info.get("installer_version"),
        "core_published_on": build_info.get("core_published_on"),
        "core_commit": source_commit,
        "runtime": {"python": platform.python_version()},
        "system": {
            "os_id": os_release.get("ID"),
            "os_name": os_release.get("PRETTY_NAME") or os_release.get("NAME"),
            "os_version_id": os_release.get("VERSION_ID"),
            "os_codename": os_release.get("VERSION_CODENAME"),
            "architecture": platform.machine() or None,
            "kernel": platform.release() or None,
            "device_tree_model": read_text(DEVICE_TREE_MODEL_PATH),
            "device_tree_model_is_printer_confirmation": False,
            "root_filesystem": read_root_filesystem(),
        },
    }


class ManagerAPIHandler(BaseHTTPRequestHandler):
    """Small read-only API handler."""

    protocol_version = "HTTP/1.0"
    timeout = 10
    server_version = "X4Manager"
    sys_version = ""

    def log_message(self, format_string: str, *args: Any) -> None:
        # Avoid writing request details or client-supplied values to logs.
        return

    def _send_json(self, status: int, payload: Dict[str, Any],
                   allow: Optional[str] = None) -> None:
        content = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self._security_headers()
        if allow:
            self.send_header("Allow", allow)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def _security_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")

    def _send_static(self, filename: str, content_type: str, max_bytes: int) -> None:
        path = WEB_ROOT / filename
        try:
            metadata = path.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > max_bytes:
                self._send_json(503, {"error": "web_asset_unavailable"})
                return
            content = path.read_bytes()
        except OSError:
            self._send_json(503, {"error": "web_asset_unavailable"})
            return
        if len(content) > max_bytes:
            self._send_json(503, {"error": "web_asset_too_large"})
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self._security_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def do_GET(self) -> None:
        parsed_url = urlsplit(self.path)
        request_path = parsed_url.path
        asset = STATIC_ASSETS.get(request_path)
        if asset is not None:
            self._send_static(*asset)
            return
        if request_path == "/api/report":
            if len(parsed_url.query) > 128:
                self._send_json(400, {"error": "invalid_query"})
                return
            query = parse_qs(parsed_url.query, keep_blank_values=False)
            models = query.get("model", [])
            if (set(query) - {"model"} or len(models) > 1
                    or (models and models[0] not in {"x4-pro", "x4-plus"})):
                self._send_json(400, {"error": "invalid_printer_model_confirmation"})
                return
            try:
                system_payload = load_system_payload()
                health = {
                    "state": "healthy",
                    "manager_id": system_payload["manager_id"],
                    "version": system_payload["version"],
                    "api_version": system_payload["api_version"],
                    "core_commit": system_payload.get("core_commit"),
                }
                self._send_json(200, collect_report(
                    model_confirmation=models[0] if models else None,
                    health=health,
                ))
            except Exception:
                # Keep internal paths and command details out of the HTTP response.
                self._send_json(503, {"error": "report_unavailable"})
            return
        if request_path != "/api/system":
            self._send_json(404, {"error": "not_found"})
            return
        try:
            payload = load_system_payload()
        except RuntimeError:
            self._send_json(503, {"error": "core_metadata_unavailable"})
            return
        self._send_json(200, payload)

    def _method_not_allowed(self) -> None:
        self._send_json(405, {"error": "method_not_allowed"}, allow="GET")

    do_HEAD = _method_not_allowed
    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_OPTIONS = _method_not_allowed


def validate_listen_address(host: str) -> str:
    address = ipaddress.IPv4Address(host)
    if host != LOOPBACK and not any(address in network for network in LAN_NETWORKS):
        raise ValueError("use loopback or a private LAN IPv4 address")
    return str(address)


def serve(port: int = DEFAULT_PORT, host: str = LOOPBACK) -> None:
    """Serve on loopback by default or on an explicitly selected LAN address."""
    server = ThreadingHTTPServer((validate_listen_address(host), port), ManagerAPIHandler)
    if host != LOOPBACK:
        print("X4 Manager: http://{}:{}/".format(host, port), flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="TCP port (default: 8081)")
    parser.add_argument("--host", default=LOOPBACK, help="listen on loopback or a private LAN IPv4 address")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        load_system_payload()
        serve(args.port, args.host)
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
