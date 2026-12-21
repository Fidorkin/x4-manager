"""Read-only local Moonraker detection and model matching."""
import http.client
import json
import math

MAX_RESPONSE = 2 * 1024 * 1024

def detect(z, entries):
    if type(z) not in (int, float) or z <= 0 or z > 1e9 or not math.isfinite(z):
        return None
    matches = []
    for profile in entries:
        for model in profile["models"]:
            rule = model.get("z_max")
            if not rule:
                continue
            if (("gt" not in rule or z > rule["gt"]) and
                ("lte" not in rule or z <= rule["lte"])):
                matches.append({"manufacturer": profile["manufacturer"]["id"], "model": model["id"]})
    return matches[0] if len(matches) == 1 else None

def read_z():
    conn = http.client.HTTPConnection("127.0.0.1", 7125, timeout=2)
    try:
        conn.request("GET", "/printer/objects/query?configfile=settings", headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return None
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            return None
        z = json.loads(raw)["result"]["status"]["configfile"]["settings"]["stepper_z"]["position_max"]
        return z if type(z) in (int, float) and 0 < z <= 1e9 and math.isfinite(z) else None
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
        return None
    finally:
        conn.close()

