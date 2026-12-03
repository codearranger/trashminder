"""Binary sensors: bin at curb, monitoring active."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import TrashMinderEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    manager = entry.runtime_data
    async_add_entities([BinAtCurb(manager), Monitoring(manager)])


class BinAtCurb(TrashMinderEntity, BinarySensorEntity):
    """On when the last check this cycle saw the bins at the curb."""

    _attr_translation_key = "bin_at_curb"
    _attr_device_class = BinarySensorDeviceClass.PRESENCE
    _attr_icon = "mdi:trash-can"

    def __init__(self, manager) -> None:
        super().__init__(manager, "bin_at_curb")

    @property
    def is_on(self) -> bool | None:
        return self.manager.bin_at_curb

    @property
    def extra_state_attributes(self) -> dict:
        last = self.manager.last
        return {
            "last_checked": last.get("checked"),
            "confidence": last.get("confidence"),
            "description": last.get("description"),
            "error": last.get("error"),
            "pickup_date": last.get("pickup"),
        }


class Monitoring(TrashMinderEntity, BinarySensorEntity):
    """On while the monitoring window is open (and monitoring is enabled)."""

    _attr_translation_key = "monitoring"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, manager) -> None:
        super().__init__(manager, "monitoring")

    @property
    def is_on(self) -> bool:
        return self.manager.monitoring
