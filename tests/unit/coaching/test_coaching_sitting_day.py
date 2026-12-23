"""The sitting day (`src/domain/coaching/sitting_day.py`, COACHING_PLATFORM_RFC §5.4.6; P13): agreed today (the agreed
weekdays and the one-off moves), sat today, and the agreed days missed in a row, walked back to the floor and passing
over a pause's days."""
from datetime import date, timedelta

import pytest

from src.domain.coaching.breaks import PauseSpan
from src.domain.coaching.day_plan import SittingDay
from src.domain.coaching.facts import Facts
from src.domain.coaching.names import AGREED_DATES, AVAILABILITY, Contact, EntryStatus, Practice
from src.domain.coaching.sitting_day import agreed_days, agreed_on, missed_days, sitting_day
from tests.support.coaching_store_kit import sitting, value

DAY = date(2027, 3, 8)                  # a Monday
START = date(2027, 1, 4)
MON_THU = value("val-s", AVAILABILITY, {"value": ("monday", "thursday")}, START, key="sittings")


def _facts(day=DAY, sat=(), spans=(), moves=(), agreed=MON_THU) -> Facts:
    values = {AVAILABILITY: (agreed,) if agreed is not None else ()}
    if moves:
        values[AGREED_DATES] = tuple(moves)
    return Facts(day=day, values=values, sittings=tuple(sitting(1, on) for on in sat), spans=tuple(spans))


def _move(id, status=EntryStatus.OPEN.value, **fields):
    return value(id, AGREED_DATES, fields, START, key=id, status=status)


def test_an_agreed_weekday_is_agreed_unless_a_move_takes_it_away_or_brings_one():
    assert agreed_on(_facts(), DAY) and not agreed_on(_facts(), DAY + timedelta(days=1))
    moved = _move("mv-1", moved_from=DAY, moved_to=DAY + timedelta(days=1))
    assert not agreed_on(_facts(moves=[moved]), DAY) and agreed_on(_facts(moves=[moved]), DAY + timedelta(days=1))
    ended = _move("mv-2", status=EntryStatus.ENDED.value, moved_from=DAY)
    assert agreed_on(_facts(moves=[ended]), DAY)
    assert not agreed_on(_facts(agreed=None), DAY)


def test_today_agreed_and_sat_and_the_next_line_given_by_the_reader():
    assert sitting_day(_facts(sat=[DAY - timedelta(days=4), DAY]), START, "toy line") == SittingDay(
        agreed_today=True, sat_today=True, next_line="toy line", missed_in_a_row=0)


@pytest.mark.parametrize("sat, missed, since", [
    ([DAY - timedelta(days=4)], 0, None),                          # Thursday sat: nothing missed since
    ([DAY - timedelta(days=7)], 1, 4),                             # Thursday missed, four days ago
    ([DAY - timedelta(days=11)], 2, 4),                            # Monday and Thursday missed
    ([DAY - timedelta(days=5)], 1, 4),                             # a sitting on another day breaks the walk too
])
def test_the_agreed_days_missed_in_a_row_since_the_last_sitting(sat, missed, since):
    out = sitting_day(_facts(sat=sat), START)
    assert (out.missed_in_a_row, out.since_missed) == (missed, since)


def test_a_paused_day_is_passed_over_and_the_walk_stops_at_the_floor():
    pause = PauseSpan(id="brk-1", start=DAY - timedelta(days=4), break_kind="toy:travel", practice=Practice.NONE,
                      contact=Contact.UNSAID, resumes_on=DAY - timedelta(days=3))
    out = sitting_day(_facts(sat=[DAY - timedelta(days=11)], spans=[pause]), START)
    assert (out.missed_in_a_row, out.since_missed) == (1, 7)       # Thursday paused, Monday a week ago missed
    assert sitting_day(_facts(), DAY - timedelta(days=4)).missed_in_a_row == 1      # the programme's first day
    assert sitting_day(_facts(), START, floor=DAY - timedelta(days=4)).missed_in_a_row == 1    # the look-back
    late = value("val-s", AVAILABILITY, {"value": ("monday", "thursday")}, DAY - timedelta(days=4), key="sittings")
    assert sitting_day(_facts(agreed=late), START).missed_in_a_row == 1            # agreed only since Thursday


def test_every_agreed_day_with_no_sitting_is_missed_but_a_paused_one_today_and_those_before_the_floor():
    pause = PauseSpan(id="brk-1", start=DAY - timedelta(days=7), break_kind="toy:travel", practice=Practice.NONE,
                      contact=Contact.UNSAID, resumes_on=DAY - timedelta(days=5))
    facts = _facts(sat=[DAY - timedelta(days=11)], spans=[pause])
    back = [(DAY - d).days for d in missed_days(facts, START, DAY - timedelta(days=18))]
    assert back == [18, 14, 4]                      # a Monday paused, a Thursday sat; today is not over yet
    assert [(DAY - d).days for d in missed_days(facts, DAY - timedelta(days=6), START)] == [4]
    assert missed_days(_facts(agreed=None), START, START) == ()


def test_the_agreed_days_of_a_span_are_both_its_ends_and_a_span_that_ends_before_it_begins_has_none():
    assert agreed_days(_facts(), DAY, DAY + timedelta(days=7)) == (DAY, DAY + timedelta(days=3), DAY + timedelta(days=7))
    assert agreed_days(_facts(), DAY, DAY - timedelta(days=1)) == ()
