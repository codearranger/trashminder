"""Config and options flow for TrashMinder."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_AI_TASK,
    CONF_ALTERNATE_ANCHOR,
    CONF_BIN_MARKER,
    CONF_BINS_ALTERNATE,
    CONF_BINS_ALWAYS,
    CONF_CAMERA,
    CONF_CUSTOM_PROMPT,
    CONF_END_TIME,
    CONF_EXTRA_HINTS,
    CONF_GO2RTC_STREAM,
    CONF_GO2RTC_URL,
    CONF_HOLIDAYS,
    CONF_INTERVAL,
    CONF_LEAD_DAYS,
    CONF_NOTIFY,
    CONF_NOTIFY_ENTITIES,
    CONF_NOTIFY_ON_DETECT,
    CONF_PICKUP_DAY,
    CONF_START_TIME,
    DEFAULT_END_TIME,
    DEFAULT_INTERVAL,
    DEFAULT_LEAD_DAYS,
    DEFAULT_PICKUP_DAY,
    DEFAULT_START_TIME,
    DOMAIN,
)
from .schedule import WEEKDAYS


def _notify_services(hass: HomeAssistant) -> list[str]:
    services = hass.services.async_services_for_domain("notify")
    return sorted(f"notify.{name}" for name in services if name != "send_message")


def _opt(key: str, defaults: dict, **kwargs) -> vol.Optional:
    """Optional key with a suggested value (so fields can be cleared)."""
    return vol.Optional(key, description={"suggested_value": defaults.get(key)}, **kwargs)


def _devices_schema(hass: HomeAssistant, d: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_CAMERA, default=d.get(CONF_CAMERA, vol.UNDEFINED)): (
                selector.EntitySelector(selector.EntitySelectorConfig(domain="camera"))
            ),
            vol.Required(CONF_AI_TASK, default=d.get(CONF_AI_TASK, vol.UNDEFINED)): (
                selector.EntitySelector(selector.EntitySelectorConfig(domain="ai_task"))
            ),
            vol.Optional(CONF_NOTIFY, default=d.get(CONF_NOTIFY, [])): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_notify_services(hass),
                    multiple=True,
                    custom_value=True,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(CONF_NOTIFY_ENTITIES, default=d.get(CONF_NOTIFY_ENTITIES, [])): (
                selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="notify", multiple=True)
                )
            ),
        }
    )


def _schedule_schema(d: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_PICKUP_DAY, default=d.get(CONF_PICKUP_DAY, DEFAULT_PICKUP_DAY)): (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=WEEKDAYS,
                        translation_key="weekday",
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            ),
            vol.Required(CONF_START_TIME, default=d.get(CONF_START_TIME, DEFAULT_START_TIME)): (
                selector.TimeSelector()
            ),
            vol.Required(CONF_END_TIME, default=d.get(CONF_END_TIME, DEFAULT_END_TIME)): (
                selector.TimeSelector()
            ),
            vol.Required(CONF_LEAD_DAYS, default=d.get(CONF_LEAD_DAYS, DEFAULT_LEAD_DAYS)): (
                selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=3, step=1, mode="box")
                )
            ),
            vol.Required(CONF_INTERVAL, default=d.get(CONF_INTERVAL, DEFAULT_INTERVAL)): (
                selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=5,
                        max=240,
                        step=5,
                        mode="box",
                        unit_of_measurement="min",
                    )
                )
            ),
            _opt(CONF_HOLIDAYS, d): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
        }
    )


def _detection_schema(d: dict) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_BIN_MARKER, d): selector.TextSelector(),
            _opt(CONF_EXTRA_HINTS, d): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
            _opt(CONF_BINS_ALWAYS, d): selector.TextSelector(),
            _opt(CONF_BINS_ALTERNATE, d): selector.TextSelector(),
            _opt(CONF_ALTERNATE_ANCHOR, d): selector.DateSelector(),
            vol.Required(
                CONF_NOTIFY_ON_DETECT, default=d.get(CONF_NOTIFY_ON_DETECT, True)
            ): selector.BooleanSelector(),
        }
    )


def _advanced_schema(d: dict) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_GO2RTC_STREAM, d): selector.TextSelector(),
            _opt(CONF_GO2RTC_URL, d): selector.TextSelector(),
            _opt(CONF_CUSTOM_PROMPT, d): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
        }
    )


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    """Normalise numbers and drop empty optional values."""
    out = dict(user_input)
    for key in (CONF_INTERVAL, CONF_LEAD_DAYS):
        if key in out:
            out[key] = int(out[key])
    return {k: v for k, v in out.items() if v not in (None, "") or k in (CONF_NOTIFY, CONF_NOTIFY_ENTITIES)}


class _StepsMixin:
    """The four steps shared by the config flow and the options flow."""

    hass: HomeAssistant
    _data: dict[str, Any]

    def _defaults(self) -> dict[str, Any]:
        return self._data

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_clean(user_input))
            return await self.async_step_schedule()
        return self.async_show_form(
            step_id="user",
            data_schema=_devices_schema(self.hass, self._defaults()),
        )

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._data.update(_clean(user_input))
            return await self.async_step_detection()
        return self.async_show_form(
            step_id="schedule", data_schema=_schedule_schema(self._defaults())
        )

    async def async_step_detection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            # Optional text fields cleared in the UI must really be removed.
            for key in (CONF_BIN_MARKER, CONF_EXTRA_HINTS, CONF_BINS_ALWAYS,
                        CONF_BINS_ALTERNATE, CONF_ALTERNATE_ANCHOR):
                self._data.pop(key, None)
            self._data.update(_clean(user_input))
            return await self.async_step_advanced()
        return self.async_show_form(
            step_id="detection", data_schema=_detection_schema(self._defaults())
        )

    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            for key in (CONF_GO2RTC_STREAM, CONF_GO2RTC_URL, CONF_CUSTOM_PROMPT):
                self._data.pop(key, None)
            self._data.update(_clean(user_input))
            return self._finish()
        return self.async_show_form(
            step_id="advanced", data_schema=_advanced_schema(self._defaults())
        )

    def _finish(self) -> ConfigFlowResult:  # pragma: no cover - overridden
        raise NotImplementedError


class TrashMinderConfigFlow(_StepsMixin, ConfigFlow, domain=DOMAIN):
    """Set up TrashMinder from the UI."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None and user_input.get(CONF_CAMERA):
            await self.async_set_unique_id(user_input[CONF_CAMERA])
            self._abort_if_unique_id_configured()
        return await super().async_step_user(user_input)

    def _finish(self) -> ConfigFlowResult:
        title = f"TrashMinder ({self._data[CONF_CAMERA]})"
        return self.async_create_entry(title=title, data=self._data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TrashMinderOptionsFlow()


class TrashMinderOptionsFlow(_StepsMixin, OptionsFlow):
    """Edit every setting after setup."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._data = {**self.config_entry.data, **self.config_entry.options}
        return await self.async_step_user()

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(data=self._data)
