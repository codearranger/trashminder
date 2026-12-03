"""Check-now button."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity

from .entity import TrashMinderEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([CheckNow(entry.runtime_data)])


class CheckNow(TrashMinderEntity, ButtonEntity):
    """Run a check immediately and send a [Test] notification with the result."""

    _attr_translation_key = "check_now"
    _attr_icon = "mdi:camera-iris"

    def __init__(self, manager) -> None:
        super().__init__(manager, "check_now")

    async def async_press(self) -> None:
        await self.manager.async_check(manual=True)
