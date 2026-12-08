import os
import glob
import socket
import platform
import subprocess
import time
import json
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import psutil
from flask import Flask, jsonify, render_template, request, send_file

app = Flask(__name__)

VERSION = "0.44.10"
AUTH_ENABLED = os.environ.get("X4_AUTH_ENABLED", "0") == "1"

SERVICES = [
    "klipper",
    "moonraker",
    "nginx",
    "makerbase-client",
    "makerbase-webcam",
    "makerbase-wlan0",
    "makerbase-time-monitor",
    "KlipperScreen",
    "xrdp",
    "x4-manager"
]


def read_file(path, default="Unknown"):
    try:
        return Path(path).read_text().strip().replace("\x00", "")
    except Exception:
        return default


def command(args):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=3
        )
        return result.stdout.strip()
    except Exception:
        return "Unknown"


def get_temperature():
    for path in sorted(glob.glob(
        "/sys/class/thermal/thermal_zone*/temp"
    )):
        try:
            value = float(read_file(path)) / 1000
            return round(value, 1)
        except Exception:
            pass
    return None


def get_services():
    result = {}
    for service in SERVICES:
        result[service] = command([
            "systemctl", "is-active", service
        ])
    return result


def get_moonraker():
    try:
        url = "http://127.0.0.1:7125/printer/info"
        with urllib.request.urlopen(url, timeout=2) as response:
            return json.load(response)["result"]
    except Exception:
        return {"state": "unavailable"}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/system")
def system_info():

    memory = psutil.virtual_memory()
    emmc = equipment.emmc_usage()
    disk = {
        "available": emmc["available"],
        "total": round(emmc["total_bytes"] / 1073741824, 2) if emmc["available"] else None,
        "used": round(emmc["used_bytes"] / 1073741824, 2) if emmc["available"] else None,
        "free": round(emmc["free_bytes"] / 1073741824, 2) if emmc["available"] else None,
        "percent": emmc["percent"] if emmc["available"] else None
    }
    swap = psutil.swap_memory()

    os_info = platform.freedesktop_os_release()

    return jsonify({
        "version": VERSION,
        "hostname": socket.gethostname(),
        "ip": command(["hostname", "-I"]),
        "os": os_info.get("PRETTY_NAME", "Unknown"),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "board": read_file("/proc/device-tree/model"),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "cpu_cores": psutil.cpu_count(),
        "temperature": get_temperature(),
        "uptime": int(time.time() - psutil.boot_time()),
        "memory": {
            "total": round(memory.total / 1048576),
            "available": round(memory.available / 1048576),
            "percent": memory.percent
        },
        "disk": disk,
        "swap": {
            "total": round(swap.total / 1048576),
            "used": round(swap.used / 1048576)
        },
        "mcu": [
            {
                "id": os.path.basename(path),
                "device": os.path.realpath(path)
            }
            for path in glob.glob("/dev/serial/by-id/*")
        ],
        "services": get_services(),
        "klipper": get_moonraker()
    })



from modules import diagnostics

DIAGNOSTIC_SECTIONS = {
    "cpu": diagnostics.cpu,
    "temperatures": diagnostics.temperatures,
    "emmc": diagnostics.emmc,
    "memory": diagnostics.memory,
    "network": diagnostics.network,
    "mcu": diagnostics.mcu,
    "software": diagnostics.software,
    "services": diagnostics.services
}


@app.route("/diagnostics")
def diagnostics_page():
    return render_template("diagnostics.html")


@app.route("/api/diagnostics/<section>")
def diagnostics_api(section):
    function = DIAGNOSTIC_SECTIONS.get(section)

    if function is None:
        return jsonify({"error": "Unknown section"}), 404

    try:
        data = function()
        if section == "software":
            data["manager_version"] = VERSION
        return jsonify(data)
    except Exception:
        app.logger.exception("Diagnostics failed")
        return jsonify({"error": "Diagnostics failed"}), 500


from modules import network_settings, public_api, hardware, config_editor, package_store, config_check, device_info, package_import, preflight, config_plan, config_history, manager_bundle, firmware_bundle, display_bundle, system_updates, feedback, config_simulation, klipper_validation, maintenance, emmc_transfer, model_profiles, config_catalog, package_status, version_inventory, component_store, equipment


def contribute_url():
    value = os.environ.get("X4_CONTRIBUTE_URL", "")
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == "https" and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment
                and parsed.path in ("", "/") and not any(c.isspace() for c in value)):
            return value.rstrip("/") + "/"
    except ValueError:
        pass
    return ""


@app.route("/contribute")
def contribute_page():
    return render_template("contribute.html", portal_url=contribute_url())


@app.context_processor
def common_template_values():
    return {"auth_enabled": AUTH_ENABLED, "manager_version": VERSION}


@app.after_request
def local_security_headers(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def local_json_request():
    # A browser on another origin cannot send this header without a
    # successful CORS preflight. This app deliberately does not enable CORS.
    return (request.headers.get("X-X4-Request") == "local"
            and request.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
            and request.is_json)

@app.route("/api/manager/uninstall", methods=["POST"])
def manager_uninstall_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 1024:
        return jsonify(error="invalid_request"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_request"), 400
    ok, result = manager_uninstaller.request_uninstall(data.get("confirmation"))
    if not ok:
        status = 409 if result == "uninstall_already_requested" else 400
        return jsonify(error=result), status
    return jsonify(status="accepted"), 202


from modules import language_pack

@app.route("/api/languages")
def languages_api():
    return jsonify(items=language_pack.installed_languages())

@app.route("/api/languages/<language>", methods=["GET", "POST"])
def language_api(language):
    if language not in language_pack.LANGUAGES:
        return jsonify(error="invalid_language_pack"), 400
    if request.method == "GET":
        try:
            return jsonify(language_pack.load_pack(language))
        except (OSError, ValueError):
            return jsonify(error="language_unavailable"), 404
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > language_pack.MAX_BYTES:
        return jsonify(error="invalid_language_pack"), 400
    if request.headers.get("X-X4-Confirm") != "import":
        return jsonify(error="confirmation_required"), 400
    try:
        return jsonify(language_pack.import_pack(request.get_data(), language))
    except ValueError:
        return jsonify(error="invalid_language_pack"), 400
    except OSError:
        return jsonify(error="language_write_failed"), 503


@app.route("/settings")
def settings_page():
    return render_template("online.html", page="settings")


@app.route("/updates")
def updates_page():
    return render_template("online.html", page="updates")


@app.route("/shops")
def shops_page():
    return render_template("online.html", page="shops")


@app.route("/announcements")
def announcements_page():
    return render_template("online.html", page="announcements")


@app.route("/api/settings", methods=["GET", "POST"])
def manager_settings():
    if request.method == "GET":
        return jsonify(network_settings.load_settings())
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(network_settings.update_settings(request.get_json(silent=True)))
    except network_settings.SettingsConflict:
        return jsonify(error="settings_changed"), 409
    except ValueError:
        return jsonify(error="invalid_settings"), 400
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/online/<kind>", methods=["POST"])
def online_api(kind):
    if kind not in ("health", "updates", "components", "shops", "announcements"):
        return jsonify(error="unknown"), 404
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    settings = network_settings.load_settings()
    if not settings["online"]:
        return jsonify(error="offline"), 403
    model = settings["model"]
    if kind not in ("health", "components") and not model:
        return jsonify(error="select_model"), 409
    try:
        if kind == "health":
            data = public_api.get_health()
            return jsonify(version=data.get("version"), status=data.get("status"),
                           updates=data.get("updates") is True)
        if kind == "components":
            return jsonify(public_api.get_components())
        if kind == "updates":
            body = request.get_json(silent=True)
            if not isinstance(body, dict):
                return jsonify(error="invalid_settings"), 400
            page = public_api.get_updates(model, before=body.get("before"))
            package_store.still_online(model)
            return jsonify(version_inventory.annotate(page, VERSION))
        func = public_api.get_shops if kind == "shops" else public_api.get_announcements
        return jsonify(items=func(model))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except public_api.APIError:
        return jsonify(error="server_unavailable"), 502



@app.route("/api/components", methods=["GET", "POST"])
def components_api():
    if request.method == "GET":
        return jsonify(component_store.inventory())
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(component_store.change(request.get_json(silent=True)))
    except component_store.ComponentError as exc:
        return jsonify(error=exc.code), exc.status
    except public_api.APIError:
        return jsonify(error="server_unavailable"), 502
    except OSError:
        return jsonify(error="settings_write_failed"), 500




@app.route("/api/equipment/emmc")
def equipment_emmc_api():
    return jsonify(equipment.emmc_usage())

@app.route("/hardware")
def hardware_page():
    return render_template("hardware.html")


@app.route("/api/hardware", methods=["GET", "POST"])
def hardware_api():
    model = network_settings.load_settings()["model"]
    if request.method == "GET":
        return jsonify(model_profiles.attach(emmc_transfer.attach(hardware.report(model))))
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get("confirm") is not True:
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(model_profiles.attach(emmc_transfer.attach(hardware.confirm(model, data.get("token")))))
    except ValueError:
        return jsonify(error="identity_stale"), 409
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/configuration")
def configuration_page():
    return render_template("configuration.html")


@app.route("/api/configuration", methods=["GET", "POST"])
def configuration_api():
    try:
        if request.method == "GET":
            name = request.args.get("path")
            return jsonify(config_editor.list_configs() if name is None
                           else config_editor.get_document(name))
        if not local_json_request():
            return jsonify(error="forbidden"), 403
        if request.content_length is None or request.content_length > 2 * 1024 * 1024:
            return jsonify(error="config_too_large"), 413
        return jsonify(config_editor.change_draft(request.get_json(silent=True)))
    except config_editor.EditorError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/packages")
def packages_page():
    return render_template("packages.html")


@app.route("/api/packages", methods=["GET", "POST"])
def packages_api():
    try:
        if request.method == "GET":
            return jsonify(package_status.inventory())
        if not local_json_request():
            return jsonify(error="forbidden"), 403
        if request.content_length is None or request.content_length > 4096:
            return jsonify(error="invalid_settings"), 400
        return jsonify(package_store.change(request.get_json(silent=True)))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except public_api.APIError:
        return jsonify(error="package_unavailable"), 409
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/configuration/check")
def configuration_check_api():
    mode = request.args.get("mode", "current")
    if mode not in ("current", "drafts"):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(config_check.inspect_configs(mode == "drafts"))
    except config_editor.EditorError as exc:
        return jsonify(error=exc.code), exc.status


@app.route("/firmware")
def firmware_page():
    return render_template("device_info.html", page="firmware")


@app.route("/display")
def display_page():
    return render_template("device_info.html", page="display")


@app.route("/api/device/<kind>")
def device_info_api(kind):
    if kind == "firmware":
        return jsonify(device_info.firmware())
    if kind == "display":
        return jsonify(device_info.display())
    return jsonify(error="unknown"), 404


@app.route("/api/packages/import", methods=["POST"])
def package_import_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(package_import.change(request.get_json(silent=True)))
    except (package_store.StoreError, config_editor.EditorError) as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/configuration/preflight")
def configuration_preflight_api():
    return jsonify(preflight.report())


@app.route("/api/configuration/plan", methods=["GET", "POST"])
def configuration_plan_api():
    try:
        if request.method == "GET":
            return jsonify(config_plan.report())
        if not local_json_request():
            return jsonify(error="forbidden"), 403
        if request.content_length is None or request.content_length > 4096:
            return jsonify(error="invalid_settings"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="invalid_settings"), 400
        if data.get("action") == "verify":
            result, _ = config_plan.verify(data.get("token"))
            return jsonify(result)
        if data.get("action") == "export":
            return send_file(config_plan.export(data.get("token")), mimetype="application/zip",
                             as_attachment=True, download_name="x4-config-plan.zip")
        return jsonify(error="invalid_settings"), 400
    except config_editor.EditorError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/configuration/history", methods=["GET", "POST"])
def configuration_history_api():
    try:
        if request.method == "GET":
            return jsonify(config_history.inventory())
        if not local_json_request():
            return jsonify(error="forbidden"), 403
        if request.content_length is None or request.content_length > 4096:
            return jsonify(error="invalid_settings"), 400
        return jsonify(config_history.change(request.get_json(silent=True)))
    except config_editor.EditorError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/packages/manager", methods=["POST"])
def manager_bundle_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(manager_bundle.inspect(data.get("key"), VERSION))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/device/firmware/inspect", methods=["POST"])
def firmware_inspect_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(firmware_bundle.inspect(data.get("key")))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/device/display/inspect", methods=["POST"])
def display_inspect_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(display_bundle.inspect(data.get("key")))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/system/updates")
def system_updates_api():
    return jsonify(system_updates.report(VERSION))


@app.route("/api/feedback", methods=["GET", "POST"])
def feedback_api():
    try:
        if request.method == "GET":
            return jsonify(feedback.public_state())
        if not local_json_request():
            return jsonify(error="forbidden"), 403
        if request.content_length is None or request.content_length > 16384:
            return jsonify(error="invalid_settings"), 400
        return jsonify(feedback.change(request.get_json(silent=True), VERSION))
    except feedback.FeedbackError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/help")
def help_page():
    return render_template("help.html")


@app.route("/api/configuration/simulate", methods=["POST"])
def configuration_simulation_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(config_simulation.run(data.get("token")))
    except config_editor.EditorError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="simulation_failed"), 409


@app.route("/api/configuration/loaded")
def configuration_loaded_api():
    return jsonify(klipper_validation.report())


@app.route("/maintenance")
def maintenance_page():
    return render_template("maintenance.html")


@app.route("/api/maintenance")
def maintenance_api():
    return jsonify(maintenance.report(VERSION))


@app.route("/api/packages/catalog", methods=["GET", "POST"])
def configuration_catalog_api():
    if request.method == "GET":
        return jsonify(config_catalog.local())
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(config_catalog.online(data.get("before")))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except (public_api.APIError, ValueError):
        return jsonify(error="server_unavailable"), 502


@app.route("/api/packages/status", methods=["POST"])
def package_status_api():
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(package_status.check(data.get("key")))
    except package_store.StoreError as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="settings_write_failed"), 500


@app.route("/api/versions", methods=["GET", "POST"])
def versions_api():
    if request.method == "GET":
        return jsonify(version_inventory.local(VERSION))
    if not local_json_request():
        return jsonify(error="forbidden"), 403
    if request.content_length is None or request.content_length > 4096:
        return jsonify(error="invalid_settings"), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="invalid_settings"), 400
    try:
        return jsonify(version_inventory.compare(data.get("key")))
    except (package_store.StoreError, config_editor.EditorError) as exc:
        return jsonify(error=exc.code), exc.status
    except OSError:
        return jsonify(error="config_unavailable"), 503


if AUTH_ENABLED:
    from modules.auth import init_auth
    init_auth(app)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8081)

