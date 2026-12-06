"""Read-only client for the public X4 API. No hardware actions or telemetry."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE_URL = "https://x4-api.fidorkin.workers.dev"
MAX_RESPONSE = 8 * 1024 * 1024
MAX_PACKAGE = 32 * 1024 ** 3
MODEL = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:-[a-zA-Z0-9][a-zA-Z0-9.-]{0,39})?")
SHA256 = re.compile(r"[a-f0-9]{64}")
CATEGORIES = {"firmware", "emmc", "configs", "macros", "interfaces", "other"}


class APIError(Exception):
    """Network, HTTP or response validation failure."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get_json(path, params=None, timeout=10):
    url = BASE_URL + path
    if params:
        url += "?" + urlencode(params)
    req = Request(url, headers={"Accept": "application/json",
                                "User-Agent": "X4-Manager"})
    try:
        with build_opener(_NoRedirect()).open(req, timeout=timeout) as response:
            if response.headers.get_content_type() != "application/json":
                raise APIError("Unexpected content type")
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise APIError("Response too large")
        data = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        raise APIError("HTTP {}".format(exc.code)) from exc
    except (URLError, OSError, UnicodeError, ValueError) as exc:
        raise APIError("API request failed") from exc
    if not isinstance(data, dict):
        raise APIError("Invalid response")
    return data


def _model(value):
    if not isinstance(value, str) or not MODEL.fullmatch(value):
        raise APIError("Invalid printer model")
    return value


def _positive_int(value, maximum):
    return type(value) is int and 0 < value <= maximum


def _text(value, maximum):
    return isinstance(value, str) and len(value) <= maximum


def _package_url(value, category):
    if not _text(value, 2048) or not value:
        return False
    try:
        u = urlsplit(value)
        if u.scheme != "https" or u.username or u.password or u.port or u.query or u.fragment:
            return False
        if category == "emmc":
            return u.hostname == "sourceforge.net" and bool(re.fullmatch(
                r"/projects/[a-z0-9_-]+/files/.+/download", u.path, re.I))
        if u.hostname == "github.com":
            return bool(re.fullmatch(
                r"/fidorkin/x4-manager/releases/download/[^/]+/[^/]+", u.path, re.I))
        return (category in {"configs", "macros"}
                and u.hostname == "raw.githubusercontent.com"
                and bool(re.fullmatch(r"/fidorkin/x4-manager/[a-f0-9]{40}/.+", u.path, re.I)))
    except ValueError:
        return False


def _validate_package(item, model):
    if not isinstance(item, dict):
        raise APIError("Invalid package")
    name = item.get("name")
    category = item.get("category")
    edition = item.get("edition")
    if edition is not None and (category not in ("configs", "macros") or edition not in ("stock", "mod", "unclassified")):
        raise APIError("Invalid configuration edition")
    if (item.get("model") != model
            or not _positive_int(item.get("id"), 2**53-1)
            or not isinstance(category, str) or category not in CATEGORIES
            or not _text(name, 240) or not name or name in (".", "..")
            or any(c in name for c in "/\\") or any(ord(c) < 32 or ord(c) == 127 for c in name)
            or not isinstance(item.get("version"), str) or not VERSION.fullmatch(item["version"])
            or not isinstance(item.get("sha256"), str) or not SHA256.fullmatch(item["sha256"])
            or not _positive_int(item.get("size_bytes"), MAX_PACKAGE)
            or not _package_url(item.get("url"), category)
            or not _text(item.get("description"), 4000)):
        raise APIError("Invalid or incompatible package")
    return item


def get_package_status(model, release, package_id, sha256):
    params = {"model": _model(model), "release": release, "package_id": package_id, "sha256": sha256}
    if (not _positive_int(release, 2**53-1) or not _positive_int(package_id, 2**53-1)
            or not isinstance(sha256, str) or not SHA256.fullmatch(sha256)):
        raise APIError("Invalid package identity")
    data = _get_json("/v1/package-status", params, timeout=5)
    if (any(data.get(k) != v or type(data.get(k)) is not type(v) for k, v in params.items())
            or data.get("status") not in ("listed", "revoked", "disabled", "unavailable")):
        raise APIError("Invalid package status")
    if data["status"] == "listed":
        package = _validate_package(data.get("package"), model)
        if (package["id"] != package_id or package["sha256"] != sha256
                or not isinstance(data.get("release_version"), str)
                or not VERSION.fullmatch(data["release_version"])):
            raise APIError("Invalid listed package")
    return data


def get_health():
    return _get_json("/v1/health")


def get_models():
    data = _get_json("/v1/models")
    items = data.get("items")
    if not isinstance(items, list):
        raise APIError("Invalid model list")
    return items


def get_updates(model, before=None):
    """Return one page of advertised releases. Never download or install packages."""
    params = {"model": _model(model)}
    if before is not None:
        if not _positive_int(before, 2**53-1):
            raise APIError("Invalid cursor")
        params["before"] = before
    data = _get_json("/v1/updates", params)
    items = data.get("items")
    cursor = data.get("before")
    if type(data.get("enabled")) is not bool or not isinstance(items, list) or len(items) > 20:
        raise APIError("Invalid update list")
    if cursor is not None and not _positive_int(cursor, 2**53-1):
        raise APIError("Invalid cursor")
    if not data["enabled"] and (items or cursor is not None):
        raise APIError("Unexpected disabled response")
    for release in items:
        if (not isinstance(release, dict) or type(release.get("schema")) is not int
                or release["schema"] != 1
                or not _positive_int(release.get("id"), 2**53-1)
                or not isinstance(release.get("version"), str)
                or not VERSION.fullmatch(release["version"])
                or not _text(release.get("notes"), 8000)
                or not isinstance(release.get("packages"), list)
                or not 1 <= len(release["packages"]) <= 40):
            raise APIError("Invalid release manifest")
        for package in release["packages"]:
            _validate_package(package, model)
    return {"enabled": data["enabled"], "items": items, "before": cursor}


def get_components():
    """Return published module and extension versions. Never download or install."""
    data = _get_json("/v1/components")
    enabled, items = data.get("enabled"), data.get("items")
    if type(enabled) is not bool or not isinstance(items, list) or len(items) > 1000:
        raise APIError("Invalid component catalog")
    if not enabled and items:
        raise APIError("Unexpected disabled catalog")
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise APIError("Invalid component")
        component_id = item.get("id")
        kind = item.get("kind")
        module_id = item.get("module_id")
        names = item.get("name")
        if (not isinstance(component_id, str) or not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", component_id)
                or component_id in seen or kind not in ("module", "extension")
                or (kind == "module" and module_id is not None)
                or (kind == "extension" and (not isinstance(module_id, str)
                    or not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", module_id)
                    or module_id == component_id))
                or not isinstance(names, dict) or not _text(names.get("ru"), 100) or not names["ru"]
                or not _text(names.get("en"), 100) or not names["en"]):
            raise APIError("Invalid component")
        seen.add(component_id)
        history, current = item.get("history"), item.get("current")
        if not isinstance(history, list) or not 1 <= len(history) <= 1000 or not isinstance(current, dict):
            raise APIError("Invalid component history")
        for release in history:
            release_names = release.get("notes") if isinstance(release, dict) else None
            try:
                parsed = urlsplit(release["url"])
                valid_url = parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password
            except (KeyError, ValueError, TypeError):
                valid_url = False
            if (not isinstance(release, dict) or not isinstance(release.get("version"), str)
                    or not VERSION.fullmatch(release["version"]) or not valid_url
                    or not isinstance(release.get("sha256"), str) or not SHA256.fullmatch(release["sha256"])
                    or not _positive_int(release.get("size_bytes"), MAX_PACKAGE)
                    or not isinstance(release_names, dict)
                    or not _text(release_names.get("ru"), 8000) or not _text(release_names.get("en"), 8000)
                    or not isinstance(release.get("published_at"), str) or len(release["published_at"]) > 64):
                raise APIError("Invalid component release")
        if current != history[0]:
            raise APIError("Invalid current component release")
    return {"enabled": enabled, "items": items}


def get_shops(model):
    return _content("/v1/shops", model)


def get_announcements(model):
    return _content("/v1/announcements", model)


def _content(path, model):
    data = _get_json(path, {"model": _model(model)})
    if not isinstance(data.get("items"), list):
        raise APIError("Invalid content list")
    return data["items"]
