"""Last snapshot image (handy for debugging and for mobile notifications)."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.image import ImageEntity

from .entity import TrashMinderEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([LastSnapshot(hass, entry.runtime_data)])


class LastSnapshot(TrashMinderEntity, ImageEntity):
    """Most recent frame sent to the AI."""

    _attr_translation_key = "last_snapshot"
    _attr_content_type = "image/jpeg"

    def __init__(self, hass, manager) -> None:
        TrashMinderEntity.__init__(self, manager, "last_snapshot")
        ImageEntity.__init__(self, hass)
        manager.image_entity = self

    @property
    def image_last_updated(self) -> datetime | None:
        return self.manager.last_image_time

    async def async_image(self) -> bytes | None:
        return self.manager.last_image
