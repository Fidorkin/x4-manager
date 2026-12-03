"""Reference model specifications, not verified factory Klipper configs."""
import math

SOURCE = "https://eu.artillery3d.com/blogs/user-stories/artillery-sidewinder-x4-pro-review-3d-printer-testing"
PROFILES = {
    "x4-pro": {"name": "Sidewinder X4 Pro", "build_volume": {"x": 240, "y": 240, "z": 260}},
    "x4-plus": {"name": "Sidewinder X4 Plus", "build_volume": {"x": 300, "y": 300, "z": 400}},
}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def assess(model, axes):
    profile = PROFILES.get(model)
    rows = []
    for axis in ("x", "y", "z"):
        observed = axes.get(axis, {}) if isinstance(axes, dict) else {}
        observed = observed if isinstance(observed, dict) else {}
        low, high = observed.get("position_min"), observed.get("position_max")
        low = low if finite(low) else None
        high = high if finite(high) else None
        nominal = profile["build_volume"][axis] if profile else None
        span = None
        state = "profile_unknown"
        if low is not None and high is not None:
            if high <= low:
                state = "profile_invalid_range"
            elif finite(high - low):
                span = round(high - low, 3)
                if nominal is not None:
                    # Travel may extend beyond the bed or be intentionally
                    # restricted by modifications. Never classify as safe.
                    state = ("profile_shorter" if high - low < nominal
                             else "profile_equal" if high - low == nominal
                             else "profile_longer")
        rows.append({"axis": axis.upper(), "nominal": nominal, "minimum": low,
                     "maximum": high, "travel": span, "state": state,
                     "factory_minimum": None, "factory_maximum": None})
    return {"model": model if profile else None, "name": profile["name"] if profile else None,
            "source": SOURCE if profile else None, "axes": rows,
            "factory_config_verified": False, "physical_model_detected": False,
            "hardware_compatible": False, "can_apply": False}


def attach(report):
    return {**report, "profile": assess(report.get("model"), report.get("snapshot", {}).get("axes"))}
