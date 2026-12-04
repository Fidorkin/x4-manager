#!/usr/bin/env python3
"""Read-only local integration checks for an installed X4 Manager.

Never POST, refresh remote repositories, write CFG, run G-code or restart services.
Print only a bounded summary, not IPs, serials, configuration text or raw errors.
"""
import argparse
import json
import re
import sys
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request

BASE = "http://127.0.0.1:8081"
MAX_REPLY = 4 * 1024**2
VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}")
PAGES = ("/", "/settings", "/hardware", "/configuration", "/packages", "/firmware",
         "/display", "/updates", "/diagnostics", "/shops", "/announcements", "/help", "/maintenance")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get(path, kind="json"):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(Request(BASE + path, method="GET"), timeout=25) as response:
        if response.status != 200:
            raise ValueError("Unexpected status")
        mime = response.headers.get_content_type()
        if mime != ("application/json" if kind == "json" else "text/html"):
            raise ValueError("Unexpected content type")
        raw = response.read(MAX_REPLY + 1)
    if len(raw) > MAX_REPLY:
        raise ValueError("Response too large")
    if kind == "html":
        return raw.decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected object")
    return data


def check(expected, fetch=get):
    rows = []

    def add(name, state, detail):
        rows.append({"check": name, "state": state, "detail": detail})

    def test(name, path, assess, kind="json"):
        try:
            state, detail = assess(fetch(path, kind))
            add(name, state, detail)
        except Exception:
            # Do not echo URLs, config text, credentials, or exception messages.
            add(name, "FAIL", "Request or response validation failed")

    def result(condition, detail="Response OK"):
        return ("PASS", detail) if condition else ("FAIL", "Unexpected response")

    def flag(data, key):
        return result(data.get(key) is False, "Installation remains disabled")

    def state_value(value, allowed):
        return value if isinstance(value, str) and value in allowed else "unknown"

    test("Manager version", "/api/system",
         lambda d: result(d.get("version") == expected, "Expected version running"))
    for path in PAGES:
        test("Page " + path, path,
             lambda html: result("Version " + expected in html and "mobile-menu" in html), "html")
    test("Settings", "/api/settings", lambda d: result(
        type(d.get("online")) is bool and d.get("model") in ("", "x4-pro", "x4-plus")))

    def identity(d):
        if d.get("hardware_compatible") is not False or not isinstance(d.get("snapshot"), dict):
            return "FAIL", "Unexpected compatibility result"
        state = state_value(d.get("status"), {"identity_match", "mcu_match_only",
            "identity_changed", "identity_incomplete", "identity_unconfirmed"})
        return ("PASS" if state == "identity_match" else "REVIEW"), state

    test("Hardware", "/api/hardware", identity)
    test("eMMC and model assessment", "/api/hardware", lambda d: result(
        isinstance(d.get("transfer"), dict) and isinstance(d.get("profile"), dict)
        and all(d["transfer"].get(k) is False for k in ("can_apply", "can_flash", "can_restart", "transfer_confirmed"))
        and all(d["profile"].get(k) is False for k in ("can_apply", "hardware_compatible", "physical_model_detected"))))

    def configs(d):
        items = d.get("items")
        if not isinstance(items, list) or not isinstance(d.get("main"), str):
            return "FAIL", "Invalid CFG listing"
        good = any(isinstance(i, dict) and i.get("path") == d["main"]
                   and i.get("editable") is True for i in items)
        return ("PASS" if good and d.get("truncated") is False else "REVIEW"), (
            "CFG entries: " + str(len(items)))

    test("CFG inventory", "/api/configuration", configs)

    def structure(d):
        if d.get("can_apply") is not False or not isinstance(d.get("issues"), list):
            return "FAIL", "Unexpected structure result"
        return ("PASS" if d.get("passed") is True and not d["issues"] else "REVIEW"), (
            "Static issues: " + str(len(d["issues"])))

    test("Current CFG structure", "/api/configuration/check?mode=current", structure)

    def readiness(d):
        if d.get("can_apply") is not False or not isinstance(d.get("checks"), list):
            return "FAIL", "Unexpected preflight result"
        failures = [c for c in d["checks"] if not isinstance(c, dict) or c.get("ok") is not True]
        return ("PASS" if d.get("preliminary_passed") is True and not failures else "REVIEW"), (
            "Preflight checks requiring review: " + str(len(failures)))

    test("Maintenance preflight", "/api/configuration/preflight", readiness)
    test("Plan journal", "/api/configuration/history", lambda d: result(isinstance(d.get("items"), list)))
    test("Package storage", "/api/packages", lambda d: result(isinstance(d.get("items"), list)
        and all(i.get("damaged") is True or (isinstance(i.get("distribution"), dict)
            and i["distribution"].get("can_install") is False) for i in d["items"])))
    test("Configuration catalog", "/api/packages/catalog", lambda d: result(
        d.get("source") == "local" and d.get("can_install") is False
        and isinstance(d.get("groups"), list)
        and {g.get("model") for g in d["groups"]} == {"x4-pro", "x4-plus"}))
    test("Component version inventory", "/api/versions", lambda d: result(
        d.get("manager_version") == expected and isinstance(d.get("candidates"), list)
        and d.get("can_install") is False))
    test("Loaded Klipper observation", "/api/configuration/loaded", lambda d: (
        ("FAIL", "Unexpected loaded config response") if any(d.get(k) is not False for k in
            ("can_restart", "can_apply", "loaded_config_verified", "restart_observed"))
        or not isinstance(d.get("checks"), list) else
        ("PASS" if d.get("observation_passed") is True else "REVIEW", "Read-only Klipper observation")))
    test("MCU page API", "/api/device/firmware", lambda d: (
        ("FAIL", "Unexpected firmware response") if d.get("flash_available") is not False
        or not isinstance(d.get("controllers"), list) else
        ("PASS" if d.get("state") == "ready" and d["controllers"] else "REVIEW",
         "MCUs: " + str(len(d["controllers"])))))
    test("Display API", "/api/device/display", lambda d: (
        ("FAIL", "Unexpected display response") if d.get("replace_available") is not False
        or not isinstance(d.get("services"), list) else
        ("PASS" if any(isinstance(s, dict) and s.get("name") in ("makerbase-client", "KlipperScreen")
                      and s.get("ActiveState") == "active" for s in d["services"]) else "REVIEW",
         "Display service inventory read")))
    test("System update cache", "/api/system/updates", lambda d: (
        ("FAIL", "Unexpected update response") if d.get("can_update") is not False
         or d.get("cached_only") is not True else
        ("PASS" if d.get("status_available") is True else "REVIEW", "Cached status only")))
    test("Feedback privacy", "/api/feedback", lambda d: result(
        type(d.get("enabled")) is bool and d.get("automatic") is False
        and "installation_id" not in d))
    test("Diagnostics version", "/api/diagnostics/software",
         lambda d: result(d.get("manager_version") == expected))
    test("Maintenance overview", "/api/maintenance", lambda d: result(
        isinstance(d.get("groups"), list) and bool(d["groups"]) and all(d.get(k) is False for k in
        ("can_apply", "can_restart", "can_flash", "can_install", "can_update"))))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Expected installed version")
    args = parser.parse_args()
    if not VERSION.fullmatch(args.version):
        parser.error("Expected numeric version X.Y.Z")
    rows = check(args.version)
    for row in rows:
        print("{state:6} {check}: {detail}".format(**row))
    counts = {s: sum(r["state"] == s for r in rows) for s in ("PASS", "REVIEW", "FAIL")}
    print("TOTAL:", len(rows), "PASS:", counts["PASS"], "REVIEW:", counts["REVIEW"], "FAIL:", counts["FAIL"])
    print("Read-only integration check; no installation or hardware safety approval.")
    return 1 if counts["FAIL"] else 2 if counts["REVIEW"] else 0


if __name__ == "__main__":
    sys.exit(main())
