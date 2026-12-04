"""Explicit opt-in statistics and manually submitted reports. No background sender."""
import fcntl
import json
import os
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, Request

from modules import network_settings, public_api

ROOT = Path(__file__).resolve().parent.parent / "config"
MAX_REPLY = 16384


class FeedbackError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


@contextmanager
def locked():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / ".feedback.lock").open("a") as file:
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise FeedbackError("feedback_busy", 409)
        yield


def load():
    try:
        path = ROOT / "feedback.json"
        if path.is_symlink() or path.stat().st_size > 4096:
            raise ValueError()
        data = json.loads(path.read_text(encoding="utf-8"))
        if (type(data.get("enabled")) is not bool
                or str(uuid.UUID(data["installation_id"])) != data["installation_id"]
                or (data["last_day"] is not None and
                    (not isinstance(data["last_day"], str) or
                     datetime.strptime(data["last_day"], "%Y-%m-%d").date().isoformat() != data["last_day"]))):
            raise ValueError()
        return data
    except FileNotFoundError:
        return {"enabled": False, "installation_id": None, "last_day": None}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise FeedbackError("feedback_state_invalid", 409)


def save(data):
    fd, temp = tempfile.mkstemp(prefix=".feedback-", dir=ROOT)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, ROOT / "feedback.json")
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def public_state(data=None):
    if data is None:
        data = load()
    return {"enabled": data["enabled"], "last_day": data["last_day"],
            "automatic": data.get("presence_enabled") is True and data["enabled"], "online": network_settings.load_settings()["online"]}


def context(version):
    settings = network_settings.load_settings()
    if not settings["online"]:
        raise FeedbackError("offline", 403)
    if settings["model"] not in ("x4-pro", "x4-plus"):
        raise FeedbackError("select_model", 409)
    return {"model": settings["model"], "version": version, "consent": True}


def post(kind, payload):
    if kind not in ("heartbeat", "report", "download-complete", "presence", "statistics-consent"):
        raise FeedbackError("invalid_settings")
    req = Request(public_api.BASE_URL + "/v1/" + kind,
                  data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                  headers={"Content-Type": "application/json", "Accept": "application/json",
                           "User-Agent": "X4-Manager"}, method="POST")
    try:
        with build_opener(ProxyHandler({}), public_api._NoRedirect()).open(req, timeout=8) as response:
            if response.headers.get_content_type() != "application/json":
                raise ValueError()
            raw = response.read(MAX_REPLY + 1)
        if len(raw) > MAX_REPLY:
            raise ValueError()
        result = json.loads(raw.decode("utf-8"))
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise ValueError()
        return result
    except HTTPError as exc:
        if exc.code == 403:
            raise FeedbackError("feedback_server_disabled", 403) from exc
        if exc.code == 429:
            raise FeedbackError("feedback_rate_limit", 429) from exc
        if exc.code == 400:
            raise FeedbackError("feedback_rejected", 400) from exc
        raise FeedbackError("feedback_delivery_unknown", 502) from exc
    except (URLError, OSError, UnicodeError, ValueError):
        # A timeout may happen after the server accepted the data.
        raise FeedbackError("feedback_delivery_unknown", 502)


def enable_online(data):
    """Save explicit consent before enabling network access; never send data."""
    if (data.get("confirm") is not True or data.get("expected_online") is not False
            or type(data.get("enabled")) is not bool
            or type(data.get("expected_enabled")) is not bool
            or data.get("consent") is not data["enabled"]):
        raise FeedbackError("feedback_consent")
    with locked(), network_settings.settings_lock():
        settings = network_settings.load_settings()
        state = load()
        if settings["online"] or state["enabled"] != data["expected_enabled"]:
            raise FeedbackError("settings_changed", 409)
        # Consent has its own existing persistent store. Save it first so
        # turning online on can never precede a requested withdrawal.
        if state["enabled"] != data["enabled"]:
            if state["enabled"] != data["enabled"]:
                state.pop("consent_synced", None)
            state["enabled"] = data["enabled"]
            if not state["enabled"]:
                state["presence_enabled"] = False
            if state["enabled"] and state["installation_id"] is None:
                state["installation_id"] = str(uuid.uuid4())
            save(state)
        try:
            settings = network_settings._write_settings({**settings, "online": True})
        except OSError as exc:
            # Two independent files are not an atomic transaction. Consent
            # may already be saved; the client must re-read both states.
            raise FeedbackError("mode_consent_partial", 500) from exc
        return {**settings, "feedback": public_state(state)}


def change(data, version):
    if not isinstance(data, dict):
        raise FeedbackError("invalid_settings")
    action = data.get("action")
    if action == "online_mode":
        return enable_online(data)
    if action == "report":
        message = data.get("message")
        if data.get("consent") is not True or not isinstance(message, str):
            raise FeedbackError("feedback_consent")
        message = message.strip()
        # API uses JavaScript string length (UTF-16 units).
        try:
            units = len(message.encode("utf-16-le")) // 2
        except UnicodeError:
            raise FeedbackError("feedback_message")
        if not 5 <= units <= 2000 or "\x00" in message:
            raise FeedbackError("feedback_message")
        with network_settings.settings_lock():
            payload = context(version)
            payload["message"] = message
            post("report", payload)
        return {"sent": True}
    with locked(), network_settings.settings_lock():
        state = load()
        if action == "settings":
            if type(data.get("enabled")) is not bool or (data["enabled"] and data.get("consent") is not True):
                raise FeedbackError("feedback_consent")
            if "automatic" in data and (type(data["automatic"]) is not bool or (data["automatic"] and not data["enabled"])):
                raise FeedbackError("feedback_consent")
            state["enabled"] = data["enabled"]
            if "automatic" in data or not state["enabled"]:
                state["presence_enabled"] = data.get("automatic", False)
            if state["installation_id"] is None:
                if not state["enabled"]:
                    return public_state(state)
                state["installation_id"] = str(uuid.uuid4())
            save(state)
            return public_state(state)
        if action != "heartbeat":
            raise FeedbackError("invalid_settings")
        if not state["enabled"]:
            raise FeedbackError("feedback_consent", 403)
        if data.get("consent") is not True:
            raise FeedbackError("feedback_consent", 403)
        payload = context(version)
        day = utc_day()
        if state["last_day"] == day:
            return {**public_state(state), "already_sent": True}
        payload["installation_id"] = state["installation_id"]
        response = post("heartbeat", payload)
        # recorded:false is ambiguous (duplicate, cap, or server switch).
        if response.get("recorded") is False:
            return {**public_state(state), "recorded": False}
        state["last_day"] = day
        save(state)
        return {**public_state(state), "recorded": True}


def report_download(metadata):
    """One explicitly consented report; never retry or block local success on failure."""
    try:
        with locked(), network_settings.settings_lock():
            settings = network_settings.load_settings()
            if not settings["online"] or settings["model"] != metadata["model"]:
                return False
            state = load()
            if state["installation_id"] is None:
                state["installation_id"] = str(uuid.uuid4())
                save(state)
            package = metadata["package"]
            result = post("download-complete", {
                "consent": True, "model": metadata["model"],
                "event_id": str(uuid.uuid4()), "installation_id": state["installation_id"],
                "release": metadata["release"], "package_id": package["id"],
                "sha256": package["sha256"],
            })
            return result.get("recorded") is True
    except (FeedbackError, OSError, ValueError):
        return False



def send_presence(version):
    """Separate explicit opt-in; no network when offline or consent withdrawn."""
    try:
        with locked(), network_settings.settings_lock():
            state = load()
            if not state["enabled"] or state.get("presence_enabled") is not True:
                return False
            payload = context(version)
            payload["installation_id"] = state["installation_id"]
            post("presence", payload)
            return True
    except (FeedbackError, OSError, ValueError):
        return False


def sync_statistics_consent(version):
    """Synchronize explicit saved consent only while ONLINE; retry on timer."""
    try:
        with locked(), network_settings.settings_lock():
            state = load()
            settings = network_settings.load_settings()
            if not settings["online"] or not state["installation_id"]:
                return False
            enabled = state["enabled"]
            model = settings["model"]
            marker = [enabled, model]
            if state.get("consent_synced") == marker:
                return True
            if not enabled and state.get("consent_synced") is None and not state.get("consent_ever_sent"):
                return True
            if enabled and model not in ("x4-pro", "x4-plus"):
                return False
            post("statistics-consent", {"installation_id": state["installation_id"],
                                        "consent": enabled, "model": model})
            state["consent_ever_sent"] = True
            state["consent_synced"] = marker
            save(state)
            return True
    except (FeedbackError, OSError, ValueError):
        return False
