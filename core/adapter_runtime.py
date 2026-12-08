"""Resolve bundled adapter metadata for a manually confirmed target; execute nothing."""

from __future__ import annotations

from typing import Any, Optional

from adapters.linux.debian_family import DebianFamilyAdapter
from adapters.printers.x4_plus import X4PlusAdapter
from adapters.printers.x4_pro import X4ProAdapter
from compatibility import debian_base_release


LINUX_ADAPTER_IMPLEMENTATIONS = {
    "linux.debian-family": DebianFamilyAdapter,
}
PRINTER_ADAPTER_IMPLEMENTATIONS: dict[str, Any] = {
    "printer.artillery.x4-pro": X4ProAdapter,
    "printer.artillery.x4-plus": X4PlusAdapter,
}


def _capabilities_match(descriptor: dict[str, Any], implementation: Any) -> bool:
    declared = descriptor.get("metadata", {}).get("capabilities")
    implemented = getattr(implementation, "capabilities", None)
    return (
        isinstance(declared, list)
        and all(isinstance(value, str) for value in declared)
        and isinstance(implemented, (set, frozenset, list, tuple))
        and all(isinstance(value, str) for value in implemented)
        and set(declared) == set(implemented)
    )


def resolve_adapters(printer_model: Optional[str],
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
    if (printer_adapter.get("implementation_state") != "implemented"):
        result["state"] = "planned_not_implemented"
        result["reason"] = "The Linux runtime adapter is implemented, but the printer-specific adapter is still planned."
        result["adapter_implementation_states"] = {
            printer_adapter["adapter_id"]: printer_adapter.get("implementation_state"),
            linux_adapter["adapter_id"]: linux_adapter.get("implementation_state"),
        }
        return result
    if linux_adapter.get("implementation_state") != "implemented":
        result["state"] = "planned_not_implemented"
        result["reason"] = "The printer adapter is present, but the Linux runtime adapter is still planned."
        return result

    printer_implementation = PRINTER_ADAPTER_IMPLEMENTATIONS.get(printer_adapter["adapter_id"])
    if printer_implementation is None:
        result["state"] = "implementation_not_bundled"
        result["reason"] = "The printer adapter descriptor is marked implemented, but its code is not allowlisted in this core."
        return result
    linux_implementation = LINUX_ADAPTER_IMPLEMENTATIONS.get(linux_adapter["adapter_id"])
    if linux_implementation is None:
        result["state"] = "implementation_not_bundled"
        result["reason"] = "The Linux adapter descriptor is marked implemented, but its code is not allowlisted in this core."
        return result
    if (not _capabilities_match(printer_adapter, printer_implementation)
            or not _capabilities_match(linux_adapter, linux_implementation)):
        result["state"] = "capability_contract_mismatch"
        result["reason"] = "The adapter descriptor capabilities do not match the allowlisted implementation."
        return result
    if compatibility.get("status") != "verified" or not compatibility.get("compatibility_verified"):
        result["state"] = "awaiting_compatibility_evidence"
        result["reason"] = "Adapter implementations exist, but this exact printer and Linux combination lacks verified evidence."
        return result

    result["state"] = "selected"
    result["reason"] = "Matching adapters and compatibility evidence are present; this resolver still executes no adapter actions."
    return result


def load_linux_adapter(os_release: dict[str, str],
                       adapter_registry: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Select an allowlisted, implemented local Linux adapter for read-only facts."""
    if adapter_registry.get("state") != "validated":
        return None, {"state": "adapter_catalog_invalid", "adapter_id": None}

    normalized = debian_base_release(os_release)
    if not normalized.get("family") or not normalized.get("base_release"):
        return None, {"state": "linux_identity_unknown", "adapter_id": None,
                      "linux": normalized}

    descriptor = next((item for item in adapter_registry.get("bundled_adapters", [])
                       if item.get("kind") == "linux"
                       and item.get("metadata", {}).get("base_family") == normalized["family"]
                       and str(normalized["base_release"]) in [
                           str(value) for value in item.get("metadata", {}).get("target_releases", [])
                       ]), None)
    if descriptor is None:
        return None, {"state": "linux_adapter_missing", "adapter_id": None,
                      "linux": normalized}

    adapter_id = descriptor.get("adapter_id")
    implementation_state = descriptor.get("implementation_state")
    if implementation_state != "implemented":
        return None, {"state": "planned_not_implemented", "adapter_id": adapter_id,
                      "linux": normalized}

    adapter_class = LINUX_ADAPTER_IMPLEMENTATIONS.get(adapter_id)
    if adapter_class is None:
        return None, {"state": "implementation_not_bundled", "adapter_id": adapter_id,
                      "linux": normalized}
    if not _capabilities_match(descriptor, adapter_class):
        return None, {"state": "capability_contract_mismatch", "adapter_id": adapter_id,
                      "linux": normalized}

    return adapter_class(), {"state": "selected_read_only", "adapter_id": adapter_id,
                             "linux": normalized}


def load_printer_adapter(printer_model: Optional[str],
                         compatibility: dict[str, Any],
                         adapter_registry: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Select an allowlisted read-only printer adapter after explicit model confirmation."""
    if adapter_registry.get("state") != "validated":
        return None, {"state": "adapter_catalog_invalid", "adapter_id": None}
    if not printer_model:
        return None, {"state": "model_confirmation_required", "adapter_id": None}

    descriptor = next((item for item in adapter_registry.get("bundled_adapters", [])
                       if item.get("kind") == "printer"
                       and item.get("metadata", {}).get("model_id") == printer_model), None)
    if descriptor is None:
        return None, {"state": "printer_adapter_missing", "adapter_id": None}

    linux = compatibility.get("linux", {})
    base_release = linux.get("base_release")
    if not base_release:
        return None, {"state": "linux_identity_unknown",
                      "adapter_id": descriptor.get("adapter_id")}
    target_releases = descriptor.get("metadata", {}).get("target_debian_base_releases", [])
    if str(base_release) not in [str(value) for value in target_releases]:
        return None, {"state": "printer_linux_target_not_planned",
                      "adapter_id": descriptor.get("adapter_id"),
                      "linux_base_release": base_release}
    if descriptor.get("implementation_state") != "implemented":
        return None, {"state": "planned_not_implemented",
                      "adapter_id": descriptor.get("adapter_id")}

    adapter_id = descriptor.get("adapter_id")
    adapter_class = PRINTER_ADAPTER_IMPLEMENTATIONS.get(adapter_id)
    if adapter_class is None:
        return None, {"state": "implementation_not_bundled", "adapter_id": adapter_id}
    if not _capabilities_match(descriptor, adapter_class):
        return None, {"state": "capability_contract_mismatch", "adapter_id": adapter_id}

    return adapter_class(), {"state": "selected_read_only", "adapter_id": adapter_id,
                             "linux_base_release": base_release}
