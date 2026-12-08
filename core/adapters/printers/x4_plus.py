"""Read-only runtime observations for the manually confirmed X4 Plus."""

from __future__ import annotations

from typing import Any


class X4PlusAdapter:
    """Query service state through the selected Linux adapter; change nothing."""

    adapter_id = "printer.artillery.x4-plus"
    capabilities = {
        "read_klipper_service_state",
        "read_moonraker_service_state",
        "read_screen_client_service_state",
    }
    service_units = {
        "klipper": "klipper.service",
        "moonraker": "moonraker.service",
        "screen_client": "makerbase-client.service",
    }

    def read_runtime(self, linux_adapter: Any) -> dict[str, Any]:
        """Collect only read-only systemd facts for known X4 Plus services."""
        return {
            role: linux_adapter.read_service_state(unit_name)
            for role, unit_name in self.service_units.items()
        }
