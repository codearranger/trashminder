"""Pure scheduling logic for TrashMinder (no Home Assistant imports).

Concepts
--------
* A *pickup* is the (holiday-adjusted) collection date for one week.
* Each pickup has a *monitoring window*: it opens at ``start`` time
  ``lead_days`` before the pickup and closes at ``end`` time on pickup day.
* Holiday rule: a holiday that falls between Monday and the nominal pickup day
  (inclusive) of the same week pushes that week's pickup back one day.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass(frozen=True)
class Pickup:
    """One collection event and its monitoring window."""

    day: date  # actual (holiday-adjusted) pickup date
    week_monday: date  # Monday of the week this pickup belongs to
    start: datetime  # window opens
    end: datetime  # window closes


def parse_holidays(text: str | list[str] | None) -> set[date]:
    """Parse holiday dates from free text (commas/whitespace/newlines, ISO dates).

    Invalid tokens are ignored so one typo can't break the schedule.
    """
    if not text:
        return set()
    if isinstance(text, str):
        tokens = text.replace(",", " ").replace(";", " ").split()
    else:
        tokens = [str(t) for t in text]
    result: set[date] = set()
    for token in tokens:
        try:
            result.add(date.fromisoformat(token.strip()))
        except ValueError:
            continue
    return result


def _pickup_day(week_monday: date, weekday: int, holidays: set[date]) -> date:
    nominal = week_monday + timedelta(days=weekday)
    shifted = any(week_monday <= h <= nominal for h in holidays)
    return nominal + timedelta(days=1) if shifted else nominal


def _build(
    week_monday: date,
    weekday: int,
    holidays: set[date],
    lead_days: int,
    start: time,
    end: time,
    tzinfo,
) -> Pickup:
    day = _pickup_day(week_monday, weekday, holidays)
    return Pickup(
        day=day,
        week_monday=week_monday,
        start=datetime.combine(day - timedelta(days=lead_days), start, tzinfo),
        end=datetime.combine(day, end, tzinfo),
    )


def active_or_next_pickup(
    now: datetime,
    weekday: int,
    holidays: set[date],
    lead_days: int,
    start: time,
    end: time,
) -> Pickup:
    """Return the pickup whose window is open now, or else the next one."""
    this_monday = now.date() - timedelta(days=now.weekday())
    candidates = [
        _build(
            this_monday + timedelta(weeks=k), weekday, holidays, lead_days, start, end, now.tzinfo
        )
        for k in range(-1, 3)
    ]
    for pickup in sorted(candidates, key=lambda p: p.day):
        if pickup.end >= now:
            return pickup
    return candidates[-1]  # unreachable in practice


def in_window(now: datetime, pickup: Pickup) -> bool:
    """True if ``now`` is inside the pickup's monitoring window."""
    return pickup.start <= now <= pickup.end


def is_check_due(now: datetime, pickup: Pickup, interval_minutes: int) -> bool:
    """True when ``now`` falls on a check slot (aligned to the window start)."""
    if not in_window(now, pickup):
        return False
    elapsed = int((now - pickup.start).total_seconds() // 60)
    return elapsed % max(interval_minutes, 1) == 0


def split_names(text: str | None) -> list[str]:
    """Split a comma separated list of bin names."""
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def bins_for(
    pickup: Pickup,
    always: str | None,
    alternate: str | None,
    anchor: date | None,
) -> str:
    """Describe which bins go out for this pickup (empty string if unconfigured)."""
    names = split_names(always)
    extra = split_names(alternate)
    if extra and anchor is not None:
        anchor_monday = anchor - timedelta(days=anchor.weekday())
        weeks = (pickup.week_monday - anchor_monday).days // 7
        if weeks % 2 == 0:
            names = names + extra
    return ", ".join(names)
