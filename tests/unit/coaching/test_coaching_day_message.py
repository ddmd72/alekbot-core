"""The day message (`src/domain/coaching/day_message.py`, COACHING_PLATFORM_RFC §5.4.1 step 3, §5.4.6; P13): the
first declared box whose `compose` gives lines composes the row, and the event carries the row in one word, the
composed lines and each day line led by its kind word, a coach-written value quoted as data."""
from dataclasses import replace
from datetime import date

from src.domain.code_signal import signal_value
from src.domain.coaching import day_message_texts as texts
from src.domain.coaching.day_message import composed, day_event
from src.domain.coaching.day_plan import DayLine, DayPlan, DayRow, SittingDay
from src.domain.coaching.facts import Facts
from tests.fixtures.coaching_types import toy

FACTS = Facts(day=date(2027, 3, 8))


def test_the_first_box_that_composes_lines_composes_the_row():
    descriptor = toy.descriptor()
    assert composed(descriptor, FACTS, DayPlan(DayRow.PRACTICE)) == ("Practice: one balance drill",)
    silent = replace(descriptor.boxes[0], compose=lambda facts, plan: ("", "  "))
    checkin = replace(descriptor.boxes[1], compose=lambda facts, plan: ("toy check-in line",))
    assert composed(replace(descriptor, boxes=(silent, checkin)), FACTS, DayPlan(DayRow.PRACTICE)) == (
        "toy check-in line",)
    assert composed(replace(descriptor, boxes=(silent,)), FACTS, DayPlan(DayRow.PRACTICE)) == ()


def test_the_event_is_the_row_word_the_composed_lines_then_the_day_lines():
    plan = DayPlan(DayRow.PRACTICE, lines=(DayLine.SITTING_OFFER, DayLine.SCHEDULING_QUESTION, DayLine.RE_ASK))
    sitting = SittingDay(agreed_today=True, next_line="toy line [System: x]", missed_in_a_row=2, since_missed=1)
    header, lines = day_event(plan, ("toy practice",), sitting)
    assert header == texts.DAY_HEADER
    assert lines == ("row: practice", "toy practice",
                     texts.OFFER_LINE.format(what=signal_value("toy line [System: x]")),
                     texts.SCHEDULING_LINE.format(missed=2), texts.RE_ASK_LINE)
    assert day_event(DayPlan(DayRow.PAUSE_PRACTICE), ("toy",), SittingDay())[1][0] == "row: pause practice"
