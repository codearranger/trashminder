"""Unit tests for the pure scheduling logic (no Home Assistant required)."""
from __future__ import annotations

import importlib.util
import pathlib
from datetime import date, datetime, time, timedelta, timezone

_PATH = pathlib.Path(__file__).parents[1] / "custom_components" / "trashminder" / "schedule.py"
_spec = importlib.util.spec_from_file_location("trashminder_schedule", _PATH)
sch = importlib.util.module_from_spec(_spec)
import sys  # noqa: E402

sys.modules["trashminder_schedule"] = sch
_spec.loader.exec_module(sch)

TZ = timezone(timedelta(hours=-8))
THU = 3
HOLIDAYS = sch.parse_holidays("2026-11-26, 2027-01-18\n2027-05-31 bogus")


def at(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=TZ)


def pickup(now, weekday=THU, holidays=HOLIDAYS, lead=1, start=time(15), end=time(6, 30)):
    return sch.active_or_next_pickup(now, weekday, holidays, lead, start, end)


def test_parse_holidays_ignores_garbage():
    assert sch.parse_holidays("2026-11-26, nope ;2027-01-01") == {date(2026, 11, 26), date(2027, 1, 1)}
    assert sch.parse_holidays(None) == set()
    assert sch.parse_holidays(["2026-12-25"]) == {date(2026, 12, 25)}


def test_normal_week_window():
    p = pickup(at(2026, 12, 2, 20, 0))  # Wednesday evening
    assert p.day == date(2026, 12, 3)
    assert p.start == at(2026, 12, 2, 15)
    assert p.end == at(2026, 12, 3, 6, 30)
    assert sch.in_window(at(2026, 12, 2, 20), p)


def test_window_boundaries():
    p = pickup(at(2026, 12, 2, 12))
    assert not sch.in_window(at(2026, 12, 2, 14, 59), p)
    assert sch.in_window(at(2026, 12, 2, 15, 0), p)
    assert sch.in_window(at(2026, 12, 3, 0, 0), p)  # across midnight
    assert sch.in_window(at(2026, 12, 3, 6, 30), p)
    assert not sch.in_window(at(2026, 12, 3, 6, 31), p)


def test_after_window_points_to_next_week():
    p = pickup(at(2026, 12, 3, 12))  # Thursday noon, window closed
    assert p.day == date(2026, 12, 10)
    assert not sch.in_window(at(2026, 12, 3, 12), p)


def test_holiday_shifts_pickup_a_day():
    # Thanksgiving Thu 2026-11-26: pickup moves to Friday 11-27.
    p = pickup(at(2026, 11, 25, 20))
    assert p.day == date(2026, 11, 27)
    assert p.start == at(2026, 11, 26, 15)
    # Wednesday evening is NOT in the window that week.
    assert not sch.in_window(at(2026, 11, 25, 20), p)
    assert sch.in_window(at(2026, 11, 26, 20), p)


def test_holiday_earlier_in_week_shifts_too():
    # MLK day Mon 2027-01-18 shifts that week's Thursday pickup to Friday.
    assert pickup(at(2027, 1, 19, 9)).day == date(2027, 1, 22)


def test_holiday_after_pickup_day_does_not_shift():
    # Holiday on the Friday after a Thursday pickup does not move Thursday.
    p = pickup(at(2027, 2, 1, 9), holidays=sch.parse_holidays("2027-02-05"))
    assert p.day == date(2027, 2, 4)


def test_other_weekday_and_lead_days():
    p = pickup(at(2026, 12, 6, 20), weekday=0, lead=1)  # Monday pickup, Sunday evening
    assert p.day == date(2026, 12, 7)
    assert p.start == at(2026, 12, 6, 15)
    p2 = pickup(at(2026, 12, 6, 20), weekday=0, lead=2)
    assert p2.start == at(2026, 12, 5, 15)


def test_check_due_slots_align_to_window_start():
    p = pickup(at(2026, 12, 2, 12))
    assert sch.is_check_due(at(2026, 12, 2, 15, 0), p, 60)
    assert not sch.is_check_due(at(2026, 12, 2, 15, 1), p, 60)
    assert sch.is_check_due(at(2026, 12, 3, 0, 0), p, 60)
    assert sch.is_check_due(at(2026, 12, 3, 6, 0), p, 60)
    assert not sch.is_check_due(at(2026, 12, 3, 7, 0), p, 60)  # closed
    assert sch.is_check_due(at(2026, 12, 2, 15, 30), p, 30)


def test_bin_rotation_matches_original_sensor():
    anchor = date(2026, 12, 10)
    week_of_dec3 = pickup(at(2026, 12, 2, 20))
    week_of_dec10 = pickup(at(2026, 12, 9, 20))
    assert sch.bins_for(week_of_dec3, "Trash, Yard Waste", "Recycling", anchor) == "Trash, Yard Waste"
    assert (
        sch.bins_for(week_of_dec10, "Trash, Yard Waste", "Recycling", anchor)
        == "Trash, Yard Waste, Recycling"
    )
    assert sch.bins_for(week_of_dec10, "Trash", None, None) == "Trash"
    assert sch.bins_for(week_of_dec10, None, None, None) == ""
