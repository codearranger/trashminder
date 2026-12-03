"""Ask a Home Assistant AI Task whether bins are at the curb."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import AI_TIMEOUT

STRUCTURE = {
    "bin_present": {
        "description": "Whether trash bins are detected at the curb on THIS property",
        "required": True,
        "selector": {"boolean": {}},
    },
    "confidence": {
        "description": "Confidence level of the detection",
        "required": True,
        "selector": {"select": {"options": ["high", "medium", "low"]}},
    },
    "note": {
        "description": (
            "Detailed description of what was found or not found, including specific "
            "locations checked"
        ),
        "required": True,
        "selector": {"text": {}},
    },
}


class DetectionError(Exception):
    """The AI task failed or returned something unusable."""


@dataclass
class Detection:
    """Result of one analysis."""

    detected: bool
    confidence: str
    description: str


def _truthy(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


async def async_detect(
    hass: HomeAssistant, ai_task_entity: str, prompt: str, media_content_id: str
) -> Detection:
    """Run ``ai_task.generate_data`` with the image attached."""
    try:
        async with asyncio.timeout(AI_TIMEOUT):
            result = await hass.services.async_call(
                "ai_task",
                "generate_data",
                {
                    "task_name": "TrashMinder bin check",
                    "entity_id": ai_task_entity,
                    "instructions": prompt,
                    "structure": STRUCTURE,
                    "attachments": [
                        {"media_content_id": media_content_id, "media_content_type": "image/jpeg"}
                    ],
                },
                blocking=True,
                return_response=True,
            )
    except TimeoutError as err:
        raise DetectionError("AI task timed out") from err
    except HomeAssistantError as err:
        raise DetectionError(f"AI task failed: {err}") from err

    data = (result or {}).get("data")
    if not isinstance(data, dict) or "bin_present" not in data:
        raise DetectionError(f"unexpected AI response: {result!r}")
    return Detection(
        detected=_truthy(data["bin_present"]),
        confidence=str(data.get("confidence", "unknown")),
        description=str(data.get("note", "")),
    )
