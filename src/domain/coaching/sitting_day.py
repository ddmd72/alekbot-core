"""The sitting day (COACHING_PLATFORM_RFC §5.4.6): what one client day holds for sittings, for the day plan. Pure.

- **Agreed today:** the day's weekday is among the agreed weekdays (`availability`'s `sittings` part), unless an
  agreed one-off move (`agreed_dates`, not ended) moves it away (`moved_from` the day), or a move puts a sitting onto
  it (`moved_to` the day).
- **Sat today:** a sitting record performed on the day (any box, open or closed), but for one that code opened and nobody
  planned or closed (`SittingRecord.by_code_alone`), here and for a missed day alike.
- **The next line:** the `what` of the next line of the unit plan in force, no ids, empty for a line that says none; None
  with no line ahead, and then `instead`, what stands in its place. Both given by the reader, since they come from the
  plan's record (`EngineReader`).
- **A missed day** is an agreed day on which the client was invited and no sitting was held. A day whose message carried
  no invitation is never one (`Facts.invited_days`): the welcome, the comeback, a day held through to its end by a
  talk, a day with no message at all. Where no message can invite, since the daily message is off or no hour is agreed
  (`can_invite`), every agreed day without a sitting is one: the reader then hands in None. A day a pause covers is not one either, though the pause was told of later.
- **Missed in a row:** walking back from the day before, the missed days until a day with a sitting; the walk stops at
  the floor: the programme's first day, the day the agreed weekdays were set (days agreed later are never missed before they were
  agreed) and the sittings' look-back. `since_missed` counts the days from the latest missed day to the day, so the
  day plan asks the scheduling question once per gap (PP-13).
- **Missed days:** every missed day of the window, by date, with the same floor; for a summary that shows them, where the question asked once per gap is the day plan's.

It opens nothing and reads nothing: `facts` holds the values in force, the spans and the sittings within the look-back.

Public interface:
    agreed_on(facts, day) -> bool
    agreed_days(facts, first, last) -> the agreed days from `first` to `last` that no pause covers
    agreed_a_week(facts) -> how many weekdays are agreed
    agreed_day_after(facts, count) -> the day the `count`-th agreed sitting still to come falls on, or None
    can_invite(facts, daily_message) -> whether a day's message goes out at all; `daily_message`: the type's own default
    missed_days(facts, start_on, floor) -> the missed days from `floor` to yesterday
    instead_of_line(facts, in_progress) -> what stands in the place of a next line, in a few words
    sitting_day(facts, start_on, next_line=None, floor=None, instead="") -> SittingDay
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import islice
from typing import Any, Final, FrozenSet, Optional, Tuple

from .anchors import exit_anchor
from .breaks import covers
from .day_message_texts import INTAKE_NOT_THROUGH, NEXT_UNIT_UNPLANNED, NO_UNIT_PLAN, UNIT_OVER
from .day_plan import SittingDay
from .facts import Facts
from .names import AGREED_DATES, AVAILABILITY, INTAKE, UNIT_RESULT, WEEKDAYS, DailyMessage, EntryStatus

SITTINGS_PART, WINDOW_PART, DAILY_MESSAGE_PART = "sittings", "window", "daily_message"
_FARTHEST: Final[int] = 1500        # days a programme's length is counted ahead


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


def _invited(facts: Facts, day: date) -> bool:
    return facts.invited_days is None or day in facts.invited_days


def can_invite(facts: Facts, daily_message: str) -> bool:
    chosen = facts.value(AVAILABILITY, DAILY_MESSAGE_PART)
    message = (chosen.fields.get("value") if chosen is not None else None) or daily_message
    return facts.value(AVAILABILITY, WINDOW_PART) is not None and message != DailyMessage.OFF.value


def _sat(facts: Facts) -> FrozenSet[date]:
    return frozenset(s.performed_on for s in facts.sittings if not s.by_code_alone)


def _earliest(facts: Facts, start_on: date, floor: Optional[date]) -> date:
    """The first day that can be a missed one (module docstring)."""
    agreed = facts.value(AVAILABILITY, SITTINGS_PART)
    return max(d for d in (start_on, agreed.envelope.on if agreed is not None else None, floor) if d is not None)


def agreed_days(facts: Facts, first: date, last: date) -> Tuple[date, ...]:
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return tuple(d for d in days if not _covered(facts, d) and agreed_on(facts, d))


def agreed_day_after(facts: Facts, count: int) -> Optional[date]:
    """The day the `count`-th agreed sitting still to come falls on, today's among them until it was held, as the
    agreement and the pauses stand now; None with no weekday agreed, or past `_FARTHEST` days."""
    if count < 1 or not _agreed_weekdays(facts):
        return None
    days = (facts.day + timedelta(days=n) for n in range(1 if facts.day in _sat(facts) else 0, _FARTHEST))
    agreed = (d for d in days if not _covered(facts, d) and agreed_on(facts, d))
    return next(islice(agreed, count - 1, None), None)


def agreed_a_week(facts: Facts) -> int:
    return len(_agreed_weekdays(facts))


def missed_days(facts: Facts, start_on: date, floor: date) -> Tuple[date, ...]:
    sat = _sat(facts)
    first = _earliest(facts, start_on, floor)
    return tuple(d for d in agreed_days(facts, first, facts.day - timedelta(days=1))
                 if d not in sat and _invited(facts, d))


def instead_of_line(facts: Facts, in_progress: bool) -> str:
    """What the records say stands where no line of a unit plan is ahead; `in_progress`: a unit with no result yet."""
    if in_progress:
        return UNIT_OVER
    if facts.value(UNIT_RESULT) is not None:
        return NEXT_UNIT_UNPLANNED
    return NO_UNIT_PLAN if exit_anchor(facts.anchors, INTAKE) is not None else INTAKE_NOT_THROUGH


def sitting_day(facts: Facts, start_on: date, next_line: Optional[str] = None,
                floor: Optional[date] = None, instead: str = "") -> SittingDay:
    """The sitting day of `facts.day` (module docstring); `floor` is the sittings' look-back (the earliest day the
    facts hold sittings for)."""
    day = facts.day
    sat = _sat(facts)
    earliest = _earliest(facts, start_on, floor)
    missed, latest = 0, None
    current = day - timedelta(days=1)
    while current >= earliest:
        if current in sat:
            break
        if not _covered(facts, current) and _invited(facts, current) and agreed_on(facts, current):
            missed += 1
            latest = latest or current
        current -= timedelta(days=1)
    return SittingDay(agreed_today=agreed_on(facts, day), sat_today=day in sat, next_line=next_line,
                      instead=instead, missed_in_a_row=missed, since_missed=(day - latest).days if latest is not None else None)
