"""Tests for prompt construction."""
from __future__ import annotations

import importlib.util
import pathlib
import sys

_PATH = pathlib.Path(__file__).parents[1] / "custom_components" / "trashminder" / "prompts.py"
_spec = importlib.util.spec_from_file_location("trashminder_prompts", _PATH)
prompts = importlib.util.module_from_spec(_spec)
sys.modules["trashminder_prompts"] = prompts
_spec.loader.exec_module(prompts)


def test_default_prompt_has_no_marker_text():
    p = prompts.build_prompt()
    assert "SYSTEMATIC SCANNING PROCESS" in p
    assert "BIN MARKER" not in p
    assert "{" not in p and "}" not in p


def test_marker_section_included():
    p = prompts.build_prompt(marker="bright white T-shaped reflective tape")
    assert "T-shaped reflective tape" in p
    assert "ALWAYS be counted as detected" in p
    assert "MARKED BINS = ALWAYS OURS" in p
    assert "{" not in p


def test_extra_hints_appended():
    assert prompts.build_prompt(extra_hints="Bins are green.").endswith("Bins are green.")


def test_custom_prompt_replaces_everything():
    assert prompts.build_prompt(marker="x", custom_prompt="  just look  ") == "just look"
