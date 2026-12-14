"""Runtime logic: schedule ticks, run checks, keep state."""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, datetime, time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ALTERNATE_ANCHOR,
    CONF_BIN_MARKER,
    CONF_BINS_ALTERNATE,
    CONF_BINS_ALWAYS,
    CONF_CAMERA,
    CONF_AI_TASK,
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
    FALLBACK_NOTIFY_SERVICE,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
)
from .detect import DetectionError, async_detect
from .notify import async_notify, wants_image_file
from .prompts import build_prompt
from .schedule import (
    WEEKDAYS,
    Pickup,
    active_or_next_pickup,
    bins_for,
    in_window,
    is_check_due,
    parse_holidays,
)
from .snapshot import SnapshotError, SnapshotSource

_LOGGER = logging.getLogger(__name__)


def _parse_time(value: str, fallback: str) -> time:
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError):
        return time.fromisoformat(fallback)


def image_file_path(hass: HomeAssistant, entry_id: str) -> str:
    """Private attachment file for one entry (not media, not served by HA)."""
    return hass.config.path(DOMAIN, f"{entry_id}.jpg")


def _write_file(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def remove_file(path: str) -> None:
    """Delete ``path`` and its folder if that leaves the folder empty."""
    try:
        os.remove(path)
    except OSError:
        return
    try:
        os.rmdir(os.path.dirname(path))
    except OSError:
        pass


class TrashMinderManager:
    """One instance per config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.opts: dict[str, Any] = {**entry.data, **entry.options}
        self.signal = SIGNAL_UPDATE.format(entry.entry_id)
        self._store: Store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self._last_slot: datetime | None = None
        self._unsub = None

        self.source = SnapshotSource(
            hass,
            self.opts[CONF_CAMERA],
            self.opts.get(CONF_GO2RTC_URL),
            self.opts.get(CONF_GO2RTC_STREAM),
        )
        self.enabled: bool = True
        self.detected_pickup: str | None = None  # ISO date of the pickup already satisfied
        self.last: dict[str, Any] = {}  # last check result
        self.last_image: bytes | None = None
        self.last_image_time: datetime | None = None
        self.image_entity = None  # set by the image platform
        self.pickup: Pickup | None = None
        self.in_window = False

    # ------------------------------------------------------------ lifecycle
    async def async_setup(self) -> None:
        stored = await self._store.async_load() or {}
        self.enabled = stored.get("enabled", True)
        self.detected_pickup = stored.get("detected_pickup")
        self.last = stored.get("last", {})
        await self._async_restore_last_image()
        self._refresh_pickup(dt_util.now())
        self._unsub = async_track_time_change(self.hass, self._tick, second=5)

    async def _async_restore_last_image(self) -> None:
        """Reload the last analysed frame so the image entity survives restarts.

        Older versions kept the frame in the media folder, where every Home
        Assistant user could browse it. That copy is read once and deleted.
        The private attachment file (only kept while a Pushover or Telegram
        target is configured) is used after that.
        """
        legacy = self._legacy_media_file()
        private = self._image_file()
        keep_private = wants_image_file(self._services())

        def _load() -> tuple[bytes, float] | None:
            loaded = None
            for path in (private, legacy):
                try:
                    with open(path, "rb") as fh:
                        loaded = loaded or (fh.read(), os.stat(path).st_mtime)
                except OSError:
                    continue
            remove_file(legacy)
            if not keep_private:
                remove_file(private)
            return loaded

        loaded = await self.hass.async_add_executor_job(_load)
        if loaded:
            self.last_image, mtime = loaded
            self.last_image_time = dt_util.utc_from_timestamp(mtime)

    async def async_unload(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    async def _async_save(self) -> None:
        await self._store.async_save(
            {"enabled": self.enabled, "detected_pickup": self.detected_pickup, "last": self.last}
        )

    @callback
    def _push(self) -> None:
        async_dispatcher_send(self.hass, self.signal)

    # --------------------------------------------------------------- config
    def _pickup_args(self) -> tuple:
        weekday = WEEKDAYS.index(self.opts.get(CONF_PICKUP_DAY, DEFAULT_PICKUP_DAY))
        return (
            weekday,
            parse_holidays(self.opts.get(CONF_HOLIDAYS)),
            int(self.opts.get(CONF_LEAD_DAYS, DEFAULT_LEAD_DAYS)),
            _parse_time(self.opts.get(CONF_START_TIME), DEFAULT_START_TIME),
            _parse_time(self.opts.get(CONF_END_TIME), DEFAULT_END_TIME),
        )

    def _refresh_pickup(self, now: datetime) -> None:
        self.pickup = active_or_next_pickup(now, *self._pickup_args())
        self.in_window = in_window(now, self.pickup)

    @property
    def bins(self) -> str:
        if not self.pickup:
            return ""
        anchor = self.opts.get(CONF_ALTERNATE_ANCHOR)
        try:
            anchor_date = date.fromisoformat(anchor) if anchor else None
        except ValueError:
            anchor_date = None
        return bins_for(
            self.pickup,
            self.opts.get(CONF_BINS_ALWAYS),
            self.opts.get(CONF_BINS_ALTERNATE),
            anchor_date,
        )

    @property
    def bin_at_curb(self) -> bool | None:
        """Last detection for the current pickup cycle (None = unknown)."""
        if self.pickup and self.last.get("pickup") == self.pickup.day.isoformat():
            if "detected" in self.last:
                return self.last["detected"]
        return None

    @property
    def monitoring(self) -> bool:
        return self.enabled and self.in_window

    async def async_set_enabled(self, value: bool) -> None:
        self.enabled = value
        await self._async_save()
        self._push()

    # ----------------------------------------------------------------- tick
    @callback
    def _tick(self, now: datetime) -> None:
        now = dt_util.as_local(now)
        before = (self.pickup, self.in_window)
        self._refresh_pickup(now)
        slot = now.replace(second=0, microsecond=0)
        due = (
            self.monitoring
            and slot != self._last_slot
            and self.detected_pickup != self.pickup.day.isoformat()
            and is_check_due(now, self.pickup, int(self.opts.get(CONF_INTERVAL, DEFAULT_INTERVAL)))
        )
        if due:
            self._last_slot = slot
            self.entry.async_create_background_task(
                self.hass, self.async_check(manual=False), f"{DOMAIN}_check"
            )
        if (self.pickup, self.in_window) != before:
            self._push()

    # ---------------------------------------------------------------- check
    def _relative_day(self, now: datetime) -> str:
        delta = (self.pickup.day - now.date()).days
        if delta == 0:
            return "today's"
        if delta == 1:
            return "tomorrow's"
        return f"{self.pickup.day.strftime('%A')}'s"

    def _services(self) -> list[str]:
        services = list(self.opts.get(CONF_NOTIFY, []))
        if not services and not self.opts.get(CONF_NOTIFY_ENTITIES):
            services = [FALLBACK_NOTIFY_SERVICE]  # HA's built-in notification bell
        return services

    def _image_file(self) -> str:
        """Private copy of the frame for Pushover / Telegram attachments.

        Lives in ``<config>/trashminder/``: outside the media folder and not
        served over HTTP by Home Assistant.
        """
        return image_file_path(self.hass, self.entry.entry_id)

    def _legacy_media_file(self) -> str:
        """Where versions before 2.1 kept the frame (inside the media folder)."""
        media_dir = self.hass.config.media_dirs.get("local") or self.hass.config.path("media")
        return os.path.join(media_dir, DOMAIN, f"{self.entry.entry_id}.jpg")

    def _image_media_id(self) -> str:
        """Media-source id of the authenticated ``Last snapshot`` image entity."""
        ent = self.image_entity
        if ent is None or not ent.entity_id:
            raise DetectionError("the Last snapshot image entity is not set up yet")
        return f"media-source://image/{ent.entity_id}"

    async def async_check(self, manual: bool = False) -> None:
        """Grab a frame, analyse it, update state and notify."""
        if self._lock.locked():
            _LOGGER.debug("Check already running; skipping")
            return
        async with self._lock:
            now = dt_util.now()
            self._refresh_pickup(now)
            prefix = "[Test] " if manual else ""
            services = self._services()
            entities = list(self.opts.get(CONF_NOTIFY_ENTITIES, []))
            # A real file is only needed for Pushover / Telegram attachments.
            path = self._image_file() if wants_image_file(services) else None
            result: dict[str, Any] = {"checked": now.isoformat(), "pickup": self.pickup.day.isoformat()}

            try:
                frame = await self.source.async_get_jpeg()
                self.last_image, self.last_image_time = frame, now
                if self.image_entity is not None:
                    self.image_entity.async_write_ha_state()
                if path:
                    await self.hass.async_add_executor_job(_write_file, path, frame)
                prompt = build_prompt(
                    self.opts.get(CONF_BIN_MARKER, ""),
                    self.opts.get(CONF_EXTRA_HINTS, ""),
                    self.opts.get(CONF_CUSTOM_PROMPT, ""),
                )
                detection = await async_detect(
                    self.hass, self.opts[CONF_AI_TASK], prompt, self._image_media_id()
                )
            except (SnapshotError, DetectionError, OSError) as err:
                _LOGGER.warning("TrashMinder check failed: %s", err)
                result["error"] = str(err)
                self.last = result
                await self._async_save()
                self._push()
                await async_notify(
                    self.hass,
                    services,
                    f"{prefix}TrashMinder could not check the bins",
                    f"Check failed: {err}. Assume the bins still need to go out "
                    f"for {self._relative_day(now)} pickup"
                    + (f" ({self.bins})" if self.bins else "")
                    + ".",
                    path if path and self.last_image else None,
                    self._image_url(),
                    entities,
                )
                return

            result.update(
                detected=detection.detected,
                confidence=detection.confidence,
                description=detection.description,
            )
            self.last = result
            if detection.detected and not manual:
                self.detected_pickup = self.pickup.day.isoformat()
            await self._async_save()
            self._push()

            bins = f" ({self.bins})" if self.bins else ""
            if detection.detected:
                if manual or self.opts.get(CONF_NOTIFY_ON_DETECT, True):
                    await async_notify(
                        self.hass,
                        services,
                        f"{prefix}Trash bins out",
                        f"Bins confirmed at the curb for {self._relative_day(now)} pickup{bins}.",
                        path,
                        self._image_url(),
                        entities,
                    )
            else:
                await async_notify(
                    self.hass,
                    services,
                    f"{prefix}Take the bins out",
                    f"Bins not seen at the curb. {self._relative_day(now).capitalize()} pickup"
                    f"{bins} - please put the bins out. ({detection.description})",
                    path,
                    self._image_url(),
                    entities,
                )

    def _image_url(self) -> str | None:
        """Relative, token-authenticated URL of the last-snapshot image entity."""
        ent = self.image_entity
        if ent is None or not ent.entity_id:
            return None
        state = self.hass.states.get(ent.entity_id)
        return state.attributes.get("entity_picture") if state else None
