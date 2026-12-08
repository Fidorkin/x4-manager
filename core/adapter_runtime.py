"""Resolve bundled adapter metadata for a manually confirmed target; execute nothing."""

from __future__ import annotations

from typing import Any


def resolve_adapters(printer_model: str | None,
                     compatibility: dict[str, Any],
                     adapter_registry: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "state": "unknown",
        "selected_adapter_ids": [],
        "execution_enabled": False,
        "reason": None,
    }
    if adapter_registry.get("state") != "validated":
        result["state"] = "adapter_catalog_invalid"
        result["reason"] = "The offline adapter catalog is unavailable or invalid."
        return result
    if not printer_model:
        result["state"] = "model_confirmation_required"
        result["reason"] = "Confirm the physical printer model before selecting a printer adapter."
        return result

    adapters = adapter_registry.get("bundled_adapters", [])
    printer_adapter = next((item for item in adapters
                            if item.get("kind") == "printer"
                            and item.get("metadata", {}).get("model_id") == printer_model), None)
    if printer_adapter is None:
        result["state"] = "printer_adapter_missing"
        result["reason"] = "No bundled printer adapter matches the manually confirmed model."
        return result

    linux = compatibility.get("linux", {})
    base_family = linux.get("family")
    base_release = linux.get("base_release")
    if not base_family or not base_release:
        result["state"] = "linux_identity_unknown"
        result["reason"] = "The Linux distribution family or base release could not be normalized."
        return result

    linux_adapter = next((item for item in adapters
                          if item.get("kind") == "linux"
                          and item.get("metadata", {}).get("base_family") == base_family
                          and str(base_release) in [str(value) for value in
                                                    item.get("metadata", {}).get("target_releases", [])]), None)
    if linux_adapter is None:
        result["state"] = "linux_adapter_missing"
        result["reason"] = "No bundled Linux adapter targets this distribution family and base release."
        return result

    printer_releases = printer_adapter.get("metadata", {}).get("target_debian_base_releases", [])
    if str(base_release) not in [str(value) for value in printer_releases]:
        result["state"] = "printer_linux_target_not_planned"
        result["reason"] = "The printer adapter does not list this Linux release as a validation target."
        return result

    result["selected_adapter_ids"] = [printer_adapter["adapter_id"], linux_adapter["adapter_id"]]
    if (printer_adapter.get("implementation_state") != "implemented"
            or linux_adapter.get("implementation_state") != "implemented"):
        result["state"] = "planned_not_implemented"
        result["reason"] = "Matching adapter descriptors are bundled, but adapter implementations are still planned."
        return result
    if compatibility.get("status") != "verified" or not compatibility.get("compatibility_verified"):
        result["state"] = "awaiting_compatibility_evidence"
        result["reason"] = "Adapter implementations exist, but this exact printer and Linux combination lacks verified evidence."
        return result

    result["state"] = "selected"
    result["reason"] = "Matching adapters and compatibility evidence are present; this resolver still executes no adapter actions."
    return result
