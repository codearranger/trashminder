"""Next pickup sensor."""
from __future__ import annotations

from datetime import date

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .entity import TrashMinderEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([NextPickup(entry.runtime_data)])


class NextPickup(TrashMinderEntity, SensorEntity):
    """Date of the pickup that is active or next up."""

    _attr_translation_key = "next_pickup"
    _attr_device_class = SensorDeviceClass.DATE
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, manager) -> None:
        super().__init__(manager, "next_pickup")

    @property
    def native_value(self) -> date | None:
        return self.manager.pickup.day if self.manager.pickup else None

    @property
    def extra_state_attributes(self) -> dict:
        pickup = self.manager.pickup
        if not pickup:
            return {}
        return {
            "bins": self.manager.bins,
            "window_start": pickup.start.isoformat(),
            "window_end": pickup.end.isoformat(),
        }
