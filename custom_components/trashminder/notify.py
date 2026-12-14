"""Send notifications through any ``notify.*`` service, attaching the image.

Image handling differs per notification platform, so known platforms get an
adapter; anything else gets a plain text message.
"""
from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

_LOGGER = logging.getLogger(__name__)


FILE_PLATFORMS = ("pushover", "telegram")


def wants_image_file(services: list[str]) -> bool:
    """True if a target needs the frame as a file on disk (Pushover, Telegram)."""
    return any(s.removeprefix("notify.").startswith(FILE_PLATFORMS) for s in services)


def build_data(service: str, image_path: str | None, image_url: str | None, allowed: bool) -> dict:
    """Return the ``data`` payload carrying the image for this notify service."""
    if service.startswith("mobile_app_") and image_url:
        return {"image": image_url}
    if service.startswith("pushover") and image_path and allowed:
        return {"attachment": image_path}
    if service.startswith("telegram") and image_path and allowed:
        return {"photo": [{"file": image_path}]}
    return {}


async def async_notify(
    hass: HomeAssistant,
    services: list[str],
    title: str,
    message: str,
    image_path: str | None = None,
    image_url: str | None = None,
    entities: list[str] | None = None,
) -> None:
    """Notify every configured target; failures are logged, never raised.

    ``services`` are legacy ``notify.<name>`` actions (image attached where the
    platform supports it); ``entities`` are notify entities, which only take text.
    """
    allowed = bool(image_path) and hass.config.is_allowed_path(image_path)
    for service in services:
        name = service.removeprefix("notify.")
        payload: dict = {"title": title, "message": message}
        data = build_data(name, image_path, image_url, allowed)
        if data:
            payload["data"] = data
        elif image_path and not allowed and name.startswith(FILE_PLATFORMS):
            _LOGGER.warning(
                "%s is not in allowlist_external_dirs, so the image was not attached "
                "to the %s notification. Add its folder to allowlist_external_dirs "
                "(see the TrashMinder README)",
                image_path,
                name,
            )
        try:
            await hass.services.async_call("notify", name, payload, blocking=True)
        except HomeAssistantError as err:
            _LOGGER.error("Notification via notify.%s failed: %s", name, err)
    if entities:
        try:
            await hass.services.async_call(
                "notify",
                "send_message",
                {"entity_id": entities, "title": title, "message": message},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.error("Notification via notify entities %s failed: %s", entities, err)
