"""TrashMinder: AI-powered reminder to put the trash bins out."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .manager import TrashMinderManager

TrashMinderConfigEntry = ConfigEntry  # runtime_data is a TrashMinderManager


async def async_setup_entry(hass: HomeAssistant, entry: TrashMinderConfigEntry) -> bool:
    """Set up TrashMinder from a config entry."""
    manager = TrashMinderManager(hass, entry)
    await manager.async_setup()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TrashMinderConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_unload()
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: TrashMinderConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
