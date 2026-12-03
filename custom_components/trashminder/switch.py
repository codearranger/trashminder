"""Enable / disable monitoring (e.g. while on vacation)."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .entity import TrashMinderEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([MonitoringEnabled(entry.runtime_data)])


class MonitoringEnabled(TrashMinderEntity, SwitchEntity):
    """Master switch for scheduled checks."""

    _attr_translation_key = "enabled"
    _attr_icon = "mdi:bell-ring"

    def __init__(self, manager) -> None:
        super().__init__(manager, "enabled")

    @property
    def is_on(self) -> bool:
        return self.manager.enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.manager.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.manager.async_set_enabled(False)
