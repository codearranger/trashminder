"""Vision prompt for TrashMinder (pure Python, no Home Assistant imports).

The wording is derived from the original, hand-tuned TrashMinder prompt. The
marker section is only included when the user describes a marker on their bins.
"""
from __future__ import annotations

_HEAD = """You are analyzing a security camera image from a residential property. Your ONLY job is to detect trash/recycling bins that have been placed out for collection.

SYSTEMATIC SCANNING PROCESS:
1. Scan the LEFT edge of the property along the street/curb
2. Scan the CENTER area near the driveway entrance/street
3. Scan the RIGHT edge of the property along the street/curb
4. Look in shadows, behind cars, partially hidden areas
5. Check near any visible sidewalks or property boundaries

WHAT TO LOOK FOR:
- Rectangular or cylindrical waste containers at curb level
- Wheeled containers (look for wheels or wheel bumps)
- Bins partially hidden by shadows, cars, or landscaping
- Multiple containers clustered together
- ANY object that could be a waste container

BIN TYPES TO IDENTIFY:
- Recycling bins (typically rectangular with wheels)
- Garbage cans (cylindrical or rectangular)
- Yard waste bins (often green colored)
- Any wheeled waste containers
"""

_MARKER = """
NIGHTTIME DETECTION AID:
- **BIN MARKER**: Our bins carry this distinctive marker: {marker}
- Reflective markers appear bright white in infrared/night images
- **CRITICAL**: Any bin showing this marker belongs to THIS property and should ALWAYS be counted as detected
- However, do NOT rely solely on the marker - bins may be present without a visible marker
"""

_GUIDELINES = """
DETECTION GUIDELINES:
- Do NOT dismiss potential bins just because they're in shadows or poorly lit
- Look for typical bin shapes, sizes, and placement patterns
- Consider the context - bins are typically placed near the curb for collection
{guideline_marker}
CRITICAL PROPERTY BOUNDARY RULE:
- **CAMERA PERSPECTIVE**: You are viewing from a security camera mounted on THIS property looking outward toward the street
- **PROPERTY IDENTIFICATION**: The area closest to the camera (foreground) is THIS property - bins here should be detected
- **STREET BOUNDARY**: Any bins across the street (in the background/distance) belong to neighbors - IGNORE these completely
- **NEIGHBOR BINS**: Even bins on the same side of the street but clearly on neighboring properties should be ignored
- **DETECTION ZONE**: Only detect bins in the immediate foreground curb area directly accessible from THIS property
- **DISTANCE CUES**: Bins that appear small/distant are likely across the street - reject these even if clearly visible
{boundary_marker}
SPATIAL REASONING GUIDELINES:
- Objects closer to the camera (larger, more detailed) = THIS property's side
- Objects farther from camera (smaller, less detailed) = across the street or neighboring properties
- Consider the natural viewing angle and depth perspective from a residential security camera
{spatial_marker}
{closing}"""


def build_prompt(marker: str = "", extra_hints: str = "", custom_prompt: str = "") -> str:
    """Return the instructions sent to the AI task.

    ``custom_prompt`` replaces everything. ``marker`` describes a distinctive
    marker on the user's bins (e.g. "bright white T-shaped reflective tape").
    ``extra_hints`` is appended as additional, user-supplied guidance.
    """
    if custom_prompt and custom_prompt.strip():
        return custom_prompt.strip()

    marker = (marker or "").strip()
    if marker:
        guideline_marker = (
            "- If you see clear bin shapes OR the marker described above, report as detected\n"
        )
        boundary_marker = (
            "- **MARKED BINS = ALWAYS OURS**: If you see the bin marker, those bins belong to "
            "THIS property regardless of perceived location - always detect them\n"
        )
        spatial_marker = (
            "- The bin marker is the definitive identifier - if you see it, it's our bin\n"
        )
        closing = (
            "Report detection if you see the bin marker OR clear bin shapes ON THIS "
            "PROPERTY'S CURB with appropriate confidence level."
        )
        marker_section = _MARKER.format(marker=marker)
    else:
        guideline_marker = "- If you see clear bin shapes, report as detected\n"
        boundary_marker = spatial_marker = ""
        closing = (
            "Report detection if you see clear bin shapes ON THIS PROPERTY'S CURB with "
            "appropriate confidence level."
        )
        marker_section = ""

    prompt = _HEAD + marker_section + _GUIDELINES.format(
        guideline_marker=guideline_marker,
        boundary_marker=boundary_marker,
        spatial_marker=spatial_marker,
        closing=closing,
    )
    if extra_hints and extra_hints.strip():
        prompt += "\n\nADDITIONAL NOTES FROM THE OWNER:\n" + extra_hints.strip()
    return prompt
