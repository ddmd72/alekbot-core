"""The sitting day (COACHING_PLATFORM_RFC §5.4.6): what one client day holds for sittings, for the day plan. Pure.

- **Agreed today:** the day's weekday is among the agreed weekdays (`availability`'s `sittings` part), unless an
  agreed one-off move (`agreed_dates`, not ended) moves it away (`moved_from` the day), or a move puts a sitting onto
  it (`moved_to` the day).
- **Sat today:** a sitting record performed on the day (any box, open or closed).
- **The next line:** the `what` of the next line of the unit plan in force, no ids; given by the reader, since it
  comes from the plan's record (`EngineReader`).
- **Missed in a row:** walking back from the day before, the agreed days with no sitting, until a day with a sitting;
  a day a pause span covers is passed over (a pause's days are never missed days), and the walk stops at the floor:
  the programme's first day, the day the agreed weekdays were set (days agreed later are never missed before they were
  agreed) and the sittings' look-back. `since_missed` counts the days from the latest missed day to the day, so the
  day plan asks the scheduling question once per gap (PP-13).
- **Missed days:** every agreed day of the window with no sitting, by date, the same days passed over and the same
  floor; for a summary that shows them, where the question asked once per gap is the day plan's.

It opens nothing and reads nothing: `facts` holds the values in force, the spans and the sittings within the look-back.

Public interface:
    agreed_on(facts, day) -> bool
    agreed_days(facts, first, last) -> the agreed days from `first` to `last` that no pause covers
    missed_days(facts, start_on, floor) -> the agreed days from `floor` to yesterday with no sitting
    sitting_day(facts, start_on, next_line=None, floor=None) -> SittingDay
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, FrozenSet, Optional, Tuple

from .breaks import covers
from .day_plan import SittingDay
from .facts import Facts
from .names import AGREED_DATES, AVAILABILITY, WEEKDAYS, EntryStatus

SITTINGS_PART = "sittings"


def _agreed_weekdays(facts: Facts) -> FrozenSet[str]:
    value = facts.value(AVAILABILITY, SITTINGS_PART)
    days: Any = value.fields.get("value") if value is not None else ()
    return frozenset(str(d) for d in (days or ()))


def agreed_on(facts: Facts, day: date) -> bool:
    """Whether `day` is an agreed sitting day under the values in force (module docstring)."""
    moves = [v for v in facts.values.get(AGREED_DATES, ()) if v.status != EntryStatus.ENDED.value]
    if any(v.fields.get("moved_to") == day for v in moves):
        return True
    if any(v.fields.get("moved_from") == day for v in moves):
        return False
    return WEEKDAYS[day.weekday()] in _agreed_weekdays(facts)


def _covered(facts: Facts, day: date) -> bool:
    return any(covers(span, day) for span in facts.spans)


def _earliest(facts: Facts, start_on: date, floor: Optional[date]) -> date:
    """The first day that can be a missed one (module docstring)."""
    agreed = facts.value(AVAILABILITY, SITTINGS_PART)
    return max(d for d in (start_on, agreed.envelope.on if agreed is not None else None, floor) if d is not None)


def agreed_days(facts: Facts, first: date, last: date) -> Tuple[date, ...]:
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return tuple(d for d in days if not _covered(facts, d) and agreed_on(facts, d))


def missed_days(facts: Facts, start_on: date, floor: date) -> Tuple[date, ...]:
    sat = {s.performed_on for s in facts.sittings}
    first = _earliest(facts, start_on, floor)
    return tuple(d for d in agreed_days(facts, first, facts.day - timedelta(days=1)) if d not in sat)


def sitting_day(facts: Facts, start_on: date, next_line: Optional[str] = None,
                floor: Optional[date] = None) -> SittingDay:
    """The sitting day of `facts.day` (module docstring); `floor` is the sittings' look-back (the earliest day the
    facts hold sittings for)."""
    day = facts.day
    sat = {s.performed_on for s in facts.sittings}
    earliest = _earliest(facts, start_on, floor)
    missed, latest = 0, None
    current = day - timedelta(days=1)
    while current >= earliest:
        if current in sat:
            break
        if not _covered(facts, current) and agreed_on(facts, current):
            missed += 1
            latest = latest or current
        current -= timedelta(days=1)
    return SittingDay(agreed_today=agreed_on(facts, day), sat_today=day in sat, next_line=next_line,
                      missed_in_a_row=missed, since_missed=(day - latest).days if latest is not None else None)
