"""The day plan (`src/domain/coaching/day_plan.py`, COACHING_PLATFORM_RFC §5.4.6): one row per client day, checked
in order, with the toy's break kind beside the kernel's."""
from datetime import date, timedelta

import pytest

from src.domain.coaching.breaks import PauseSpan, registered_break_kinds
from src.domain.coaching.day_plan import DayLine, DayPlan, DayRow, SittingDay, plan_day
from src.domain.coaching.facts import Facts, TypeFacts
from src.domain.coaching.names import Contact, Practice, SpanKind
from src.domain.coaching.switches import Switches
from tests.fixtures.coaching_types.toy import VOCABULARY

KINDS = registered_break_kinds(VOCABULARY)
START = date(2027, 2, 1)
DAY = date(2027, 3, 8)
SWITCHES = Switches()


def _span(kind="ordinary", practice=Practice.A_LITTLE, contact=Contact.UNSAID, start=DAY - timedelta(days=30),
          resumes_on=None, ended_on=None, span_kind=SpanKind.PAUSE):
    return PauseSpan(id="brk-1", start=start, break_kind=kind, practice=practice, contact=contact,
                     span_kind=span_kind, resumes_on=resumes_on, ended_on=ended_on)


def _plan(spans=(), contact_days=(DAY - timedelta(days=1),), message=None, sitting=SittingDay(), content_due=False):
    facts = Facts(day=DAY, spans=tuple(spans), contact_days=tuple(contact_days),
                  type_facts=TypeFacts(content_due=content_due))
    return plan_day(facts, SWITCHES, KINDS, START, message, sitting)


@pytest.mark.parametrize("plan, row", [
    (lambda: _plan(spans=[_span(span_kind=SpanKind.END)]), DayRow.NOTHING),
    (lambda: _plan(message="off"), DayRow.NOTHING),
    (lambda: _plan(spans=[_span(resumes_on=DAY)], contact_days=()), DayRow.WELCOME),
    (lambda: _plan(spans=[_span()]), DayRow.PAUSE_NOTE),                                     # start + 30, open
    (lambda: _plan(spans=[_span(contact=Contact.MAY_WRITE)]), DayRow.NOTHING),                # no note, and not a third day
    (lambda: _plan(spans=[_span(contact=Contact.MAY_WRITE, start=DAY - timedelta(days=32))]), DayRow.PAUSE_PRACTICE),
    (lambda: _plan(spans=[_span(start=DAY - timedelta(days=29))]), DayRow.PAUSE_PRACTICE),
    (lambda: _plan(spans=[_span("illness_or_loss", Practice.NONE)]), DayRow.NOTHING),           # no note, no practice
    (lambda: _plan(spans=[_span("toy:travel", Practice.NONE)]), DayRow.NOTHING),
    (lambda: _plan(contact_days=[DAY - timedelta(days=7)]), DayRow.COMEBACK),
    (lambda: _plan(contact_days=[DAY - timedelta(days=8)]), DayRow.NOTHING),                    # past the ladder
    (lambda: _plan(), DayRow.PRACTICE),
])
def test_the_first_row_that_holds_is_the_days(plan, row):
    assert plan().row is row


def test_the_welcome_is_not_sent_once_they_wrote_on_the_day():
    assert _plan(spans=[_span(resumes_on=DAY)], contact_days=[DAY]).row is DayRow.PRACTICE


def test_practice_after_three_full_silent_days_is_smaller():
    assert _plan(contact_days=[DAY - timedelta(days=4)]) == DayPlan(DayRow.PRACTICE, smaller=True)
    assert not _plan(contact_days=[DAY - timedelta(days=3)]).smaller


@pytest.mark.parametrize("since, smaller", [(3, False), (4, True), (6, True)])
def test_the_message_gets_smaller_after_the_third_full_silent_day(since, smaller):
    assert _plan(contact_days=[DAY - timedelta(days=since)]) == DayPlan(DayRow.PRACTICE, smaller=smaller)


@pytest.mark.parametrize("since, smaller", [(2, False), (3, True)])
def test_after_a_welcome_nobody_answered_the_welcome_day_is_the_first_silent_one(since, smaller):
    assert _plan(spans=[_span(resumes_on=DAY - timedelta(days=since))], contact_days=[]).smaller is smaller


def test_the_sitting_offer_rides_an_agreed_day_and_a_day_with_its_sitting_gets_no_message():
    offer = SittingDay(agreed_today=True, next_line="balance on one foot")
    assert _plan(sitting=offer).lines == (DayLine.SITTING_OFFER,)
    assert _plan(sitting=SittingDay(agreed_today=True, next_line="x", sat_today=True)) == DayPlan(DayRow.NOTHING)
    assert _plan(sitting=SittingDay(agreed_today=True)).lines == (DayLine.SITTING_OFFER,)
    assert _plan(sitting=SittingDay(next_line="x")).lines == ()


def test_a_lighter_message_sends_only_on_a_sitting_day_or_with_content_due():
    assert _plan(message="lighter").row is DayRow.NOTHING
    assert _plan(message="lighter", content_due=True).row is DayRow.PRACTICE
    assert _plan(message="lighter", sitting=SittingDay(agreed_today=True)).row is DayRow.PRACTICE


@pytest.mark.parametrize("sitting, asked", [
    (SittingDay(next_line="toy line", missed_in_a_row=2, since_missed=1), True),     # the gap reached the count
    (SittingDay(next_line="toy line", missed_in_a_row=2, since_missed=2), False),    # asked once per gap
    (SittingDay(next_line="toy line", missed_in_a_row=1, since_missed=1), False),
    (SittingDay(next_line="toy line", missed_in_a_row=3, since_missed=1), False),
    (SittingDay(missed_in_a_row=2, since_missed=1), False),                          # no unit in progress
])
def test_the_scheduling_question_comes_once_the_day_after_the_missed_count_is_reached(sitting, asked):
    assert (DayLine.SCHEDULING_QUESTION in _plan(sitting=sitting).lines) is asked


def test_under_a_limit_of_one_the_practice_row_carries_the_re_ask():
    facts = Facts(day=DAY, contact_days=(DAY - timedelta(days=1),))
    assert plan_day(facts, SWITCHES, KINDS, START, None, SittingDay(), 1).lines == (DayLine.RE_ASK,)
    assert plan_day(facts, SWITCHES, KINDS, START, None, SittingDay(), 2).lines == ()
    assert plan_day(facts, SWITCHES, KINDS, START, None, SittingDay(), None).lines == ()
    offer = SittingDay(agreed_today=True, next_line="toy line")
    assert plan_day(facts, SWITCHES, KINDS, START, None, offer, 1).lines == (DayLine.SITTING_OFFER, DayLine.RE_ASK)
