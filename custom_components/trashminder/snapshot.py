"""Get a JPEG frame from (almost) any camera.

Strategy, in order:

1. ``go2rtc_stream`` option set -> pull a frame from that go2rtc stream.
2. Google Home / Nest cameras without an RTSP stream are WebRTC-only and have
   no real still image (HA returns a dummy), so register the camera in go2rtc
   using HA's own Nest credentials and decode a single live keyframe.
3. Everything else: ask Home Assistant for the camera's still image (ONVIF,
   RTSP/generic, UniFi, Reolink, Ring, Nest cameras with RTSP, ...).

Frames are returned at native resolution (never downscaled).
"""
from __future__ import annotations

import asyncio
import io
import logging
from urllib.parse import quote

from aiohttp import ClientError, ClientTimeout

from homeassistant.components import camera as camera_component
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import GO2RTC_CANDIDATES

_LOGGER = logging.getLogger(__name__)

NEST_DOMAIN = "nest"
JPEG_QUALITY = 92
MIN_IMAGE_BYTES = 2000  # smaller than this is a placeholder, not a photo
# go2rtc 1.10+: a cold stream connects and yields a keyframe in ~3-4s.
FRAME_ATTEMPT_TIMEOUTS = (8.0, 6.0, 6.0)


class SnapshotError(Exception):
    """Raised when no usable frame could be obtained."""


def _as_jpeg(data: bytes) -> bytes:
    """Return JPEG bytes; convert PNG/other formats if needed."""
    if data[:2] == b"\xff\xd8":
        return data
    from PIL import Image  # bundled with Home Assistant

    out = io.BytesIO()
    Image.open(io.BytesIO(data)).convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY)
    return out.getvalue()


def decode_keyframe(mp4: bytes) -> bytes | None:
    """Decode the first decodable video frame of an MP4 into JPEG bytes.

    Right after a cold start go2rtc may hand back a clip that begins without
    a usable keyframe, so undecodable packets are skipped.
    """
    import av  # bundled with Home Assistant (stream integration)

    try:
        with av.open(io.BytesIO(mp4)) as container:
            stream = container.streams.video[0]
            for packet in container.demux(stream):
                try:
                    frames = packet.decode()
                except av.error.FFmpegError:
                    continue
                for frame in frames:
                    out = io.BytesIO()
                    frame.to_image().convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY)
                    return out.getvalue()
    except av.error.FFmpegError as err:
        _LOGGER.debug("mp4 not decodable: %s", err)
    return None


class SnapshotSource:
    """Fetches frames for one camera entity."""

    def __init__(
        self,
        hass: HomeAssistant,
        camera_entity: str,
        go2rtc_url: str | None = None,
        go2rtc_stream: str | None = None,
    ) -> None:
        self.hass = hass
        self.camera_entity = camera_entity
        self._configured_url = (go2rtc_url or "").rstrip("/")
        self._configured_stream = (go2rtc_stream or "").strip()
        self._resolved_url: str | None = None
        self._lock = asyncio.Lock()
        self._nest_stream = "trashminder_" + camera_entity.replace("camera.", "")

    # ------------------------------------------------------------------ API
    async def async_get_jpeg(self) -> bytes:
        """Return a JPEG frame or raise SnapshotError."""
        async with self._lock:
            errors: list[str] = []

            if self._configured_stream:
                try:
                    return await self._frame_from_go2rtc(self._configured_stream)
                except SnapshotError as err:
                    errors.append(f"go2rtc stream '{self._configured_stream}': {err}")

            # Nest / Google Home cameras that expose no RTSP stream are WebRTC-only.
            # Home Assistant hands back a dummy placeholder for their "still image",
            # so never use that: go straight to go2rtc.
            if self._is_nest() and not await self._has_stream_source():
                try:
                    return await self._frame_from_nest()
                except SnapshotError as err:
                    errors.append(f"Nest via go2rtc: {err}")
                raise SnapshotError("; ".join(errors))

            try:
                image = await camera_component.async_get_image(
                    self.hass, self.camera_entity, timeout=15
                )
                if len(image.content) >= MIN_IMAGE_BYTES:
                    return await self.hass.async_add_executor_job(_as_jpeg, image.content)
                errors.append("camera returned a placeholder-sized image")
            except (HomeAssistantError, TimeoutError) as err:
                errors.append(f"camera still image: {err}")

            raise SnapshotError("; ".join(errors) or "no frame available")

    # -------------------------------------------------------------- helpers
    def _is_nest(self) -> bool:
        entry = er.async_get(self.hass).async_get(self.camera_entity)
        return bool(entry and entry.platform == NEST_DOMAIN)

    async def _has_stream_source(self) -> bool:
        try:
            return bool(
                await camera_component.async_get_stream_source(self.hass, self.camera_entity)
            )
        except HomeAssistantError:
            return False

    async def _go2rtc_base(self) -> str:
        if self._resolved_url:
            return self._resolved_url
        session = async_get_clientsession(self.hass)
        candidates = [self._configured_url] if self._configured_url else GO2RTC_CANDIDATES
        for base in candidates:
            try:
                async with session.get(f"{base}/api", timeout=ClientTimeout(total=2)) as resp:
                    if resp.status == 200:
                        self._resolved_url = base
                        _LOGGER.debug("Using go2rtc at %s", base)
                        return base
            except (ClientError, TimeoutError):
                continue
        raise SnapshotError(
            "go2rtc not reachable (install the go2rtc add-on or set its URL in the "
            "TrashMinder options)"
        )

    async def _frame_from_go2rtc(self, stream: str, register=None) -> bytes:
        """Pull a one-keyframe MP4 for ``stream`` and decode it.

        ``register`` is an async callable that creates the stream when go2rtc
        answers 404 (add-on restarted / first use).
        """
        base = await self._go2rtc_base()
        session = async_get_clientsession(self.hass)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 25
        registered = False
        attempt = 0
        while attempt < len(FRAME_ATTEMPT_TIMEOUTS):
            budget = min(FRAME_ATTEMPT_TIMEOUTS[attempt], deadline - loop.time())
            if budget < 1.0:
                break
            try:
                async with session.get(
                    f"{base}/api/frame.mp4",
                    params={"src": stream},
                    timeout=ClientTimeout(total=budget),
                ) as resp:
                    if resp.status == 404 and register and not registered:
                        await register(base)
                        registered = True
                        continue  # same attempt, stream now exists
                    if resp.status == 200:
                        data = await resp.read()
                        if data:
                            jpeg = await self.hass.async_add_executor_job(decode_keyframe, data)
                            if jpeg:
                                return jpeg
                    else:
                        raise SnapshotError(f"go2rtc HTTP {resp.status} for '{stream}'")
            except (ClientError, TimeoutError):
                _LOGGER.debug("frame attempt %s for %s timed out", attempt + 1, stream)
            attempt += 1
        raise SnapshotError(f"no decodable frame from go2rtc stream '{stream}'")

    async def _frame_from_nest(self) -> bytes:
        return await self._frame_from_go2rtc(self._nest_stream, register=self._register_nest)

    async def _register_nest(self, base: str) -> None:
        """Create a go2rtc ``nest:`` stream using Home Assistant's Nest credentials."""
        ent = er.async_get(self.hass).async_get(self.camera_entity)
        device = dr.async_get(self.hass).async_get(ent.device_id) if ent and ent.device_id else None
        entry = (
            self.hass.config_entries.async_get_entry(ent.config_entry_id)
            if ent and ent.config_entry_id
            else None
        )
        if not (device and entry):
            raise SnapshotError("cannot resolve the Nest device / config entry")

        sdm_name = next((i[1] for i in device.identifiers if i[0] == NEST_DOMAIN), None)
        if not sdm_name:
            raise SnapshotError("Nest device id not found")
        try:
            impl = await config_entry_oauth2_flow.async_get_config_entry_implementation(
                self.hass, entry
            )
            src = (
                "nest:?client_id={cid}&client_secret={sec}&refresh_token={rt}"
                "&project_id={pid}&device_id={did}"
            ).format(
                cid=quote(impl.client_id, safe=""),
                sec=quote(impl.client_secret, safe=""),
                rt=quote(entry.data["token"]["refresh_token"], safe=""),
                pid=quote(entry.data["project_id"], safe=""),
                did=quote(sdm_name.split("/")[-1], safe=""),  # bare id, not the full path
            )
        except (KeyError, HomeAssistantError) as err:
            raise SnapshotError(f"Nest credentials unavailable: {err}") from err

        session = async_get_clientsession(self.hass)
        async with session.put(
            f"{base}/api/streams",
            params={"name": self._nest_stream, "src": src},
            timeout=ClientTimeout(total=5),
        ) as resp:
            if resp.status >= 400:
                raise SnapshotError(f"go2rtc refused the Nest stream (HTTP {resp.status})")
        _LOGGER.debug("Registered go2rtc Nest stream %s", self._nest_stream)
